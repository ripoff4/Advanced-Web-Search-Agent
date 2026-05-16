import os
import json
import time
import hashlib
import asyncio

from urllib.parse import urlparse
from datetime import datetime

import requests

from dotenv import load_dotenv

from bs4 import BeautifulSoup

from sentence_transformers import (
    CrossEncoder
)

from langchain_openai import ChatOpenAI

from crawl4ai import AsyncWebCrawler

from backend.config import (
    SERPER_PAGES,
    SERPER_LANGUAGE,
    SERPER_COUNTRY,
    TOP_PAGES,
    PAGE_CONTENT_SIZE
)

load_dotenv()

llm = ChatOpenAI(
    model="gpt-4o-mini",
    api_key=os.getenv("OPENAI_API_KEY"),
    temperature=0
)

reranker = CrossEncoder(
    "BAAI/bge-reranker-base"
)

AUTHORITY_WEIGHTS = {
    "reddit.com": 1.0,
    "openai.com": 1.2,
    "anthropic.com": 1.2,
    "github.com": 1.1,
    "medium.com": 0.8,
    "youtube.com": 0.7,
    "towardsdatascience.com": 0.9,
    "arxiv.org": 1.2
}

CACHE = {}


def get_cache_key(data):

    return hashlib.md5(
        str(data).encode()
    ).hexdigest()


def get_cached(key):

    value = CACHE.get(key)

    if not value:
        return None

    if time.time() > value["expiry"]:
        del CACHE[key]
        return None

    return value["data"]


def set_cache(
    key,
    data,
    ttl=3600
):

    CACHE[key] = {
        "data": data,
        "expiry": time.time() + ttl
    }


def classify_query(query):

    cache_key = get_cache_key(
        f"classify:{query}"
    )

    cached = get_cached(cache_key)

    if cached:
        return cached

    prompt = f"""
    You are a query classification system.

    Return ONLY valid JSON.

    QUERY:
    {query}

    CATEGORIES:
    - latest_news
    - trend
    - historical
    - comparison
    - evergreen

    TIME RANGE:
    - qdr:h
    - qdr:d
    - qdr:w
    - qdr:m
    - qdr:y
    - null
    """

    response = llm.invoke(prompt)

    data = json.loads(
        response.content
    )

    set_cache(
        cache_key,
        data
    )

    return data


def get_urls(
    query,
    query_classified_json
):

    category = query_classified_json.get(
        "category"
    )

    endpoint = "search"

    if category in [
        "latest_news",
        "trend"
    ]:
        endpoint = "news"

    url = (
        f"https://google.serper.dev/{endpoint}"
    )

    payload = {
        "q": query,
        "gl": SERPER_COUNTRY,
        "hl": SERPER_LANGUAGE,
        "num": SERPER_PAGES
    }

    if category == "trend":

        payload["q"] = (
            f"{query} site:reddit.com"
        )

    time_range = (
        query_classified_json.get(
            "time_range"
        )
    )

    if time_range:
        payload["tbs"] = time_range

    headers = {
        "X-API-KEY": os.getenv(
            "SERPER_API_KEY"
        ),
        "Content-Type": "application/json"
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    results = (
        data.get("organic", [])
    )

    if endpoint == "news":
        results = data.get("news", [])

    urls = []

    for result in results:

        link = result.get("link")

        if link:
            urls.append(link)

    return urls


def deduplicate_urls(urls):

    seen = set()

    unique_urls = []

    for url in urls:

        normalized = (
            url.strip("/")
            .lower()
        )

        if normalized in seen:
            continue

        seen.add(normalized)

        unique_urls.append(url)

    return unique_urls


def extract_published_date(html):

    soup = BeautifulSoup(
        html,
        "html.parser"
    )

    meta_fields = [
        "article:published_time",
        "publish-date",
        "datePublished",
        "pubdate"
    ]

    for field in meta_fields:

        tag = soup.find(
            "meta",
            attrs={
                "property": field
            }
        )

        if not tag:
            tag = soup.find(
                "meta",
                attrs={
                    "name": field
                }
            )

        if tag:

            content = tag.get(
                "content"
            )

            if content:

                try:
                    return datetime.fromisoformat(
                        content.replace(
                            "Z",
                            "+00:00"
                        )
                    )

                except:
                    pass

    return None


async def get_page_content(urls):

    async with AsyncWebCrawler() as crawler:

        tasks = [
            crawler.arun(url=url)
            for url in urls
        ]

        results = await asyncio.gather(
            *tasks,
            return_exceptions=True
        )

        pages = []

        for url, result in zip(
            urls,
            results
        ):

            if isinstance(
                result,
                Exception
            ):
                continue

            html = getattr(
                result,
                "html",
                ""
            )

            published_date = (
                extract_published_date(
                    html
                )
            )

            pages.append({
                "url": url,
                "content": result.markdown[
                    :PAGE_CONTENT_SIZE
                ],
                "published_date":
                    published_date
            })

        return pages


def get_domain(url):

    return urlparse(url).netloc.replace(
        "www.",
        ""
    )


def get_authority_score(url):

    domain = get_domain(url)

    return AUTHORITY_WEIGHTS.get(
        domain,
        0.9
    )


def get_recency_score(
    published_date
):

    if not published_date:
        return 0

    try:

        days_old = (
            datetime.now(
                published_date.tzinfo
            )
            -
            published_date
        ).days

        if days_old < 0:
            days_old = 0

        return 1 / (1 + days_old)

    except:
        return 0


def calculate_final_score(
    semantic_score,
    recency_score,
    authority_score
):

    return (
        semantic_score * 0.7
        +
        recency_score * 0.2
        +
        authority_score * 0.1
    )


def page_reranking(
    query,
    pages
):

    pairs = []

    for page in pages:

        content = page[
            "content"
        ][:3000]

        pairs.append([
            query,
            content
        ])

    semantic_scores = (
        reranker.predict(pairs)
    )

    ranked_pages = []

    for page, semantic_score in zip(
        pages,
        semantic_scores
    ):

        recency_score = (
            get_recency_score(
                page.get(
                    "published_date"
                )
            )
        )

        authority_score = (
            get_authority_score(
                page["url"]
            )
        )

        final_score = (
            calculate_final_score(
                semantic_score,
                recency_score,
                authority_score
            )
        )

        ranked_pages.append({
            **page,
            "semantic_score":
                float(
                    semantic_score
                ),
            "recency_score":
                float(
                    recency_score
                ),
            "authority_score":
                float(
                    authority_score
                ),
            "final_score":
                float(
                    final_score
                )
        })

    ranked_pages.sort(
        key=lambda x:
            x["final_score"],
        reverse=True
    )

    return ranked_pages[
        :TOP_PAGES
    ]


def chunk_text(
    text,
    chunk_size=1200,
    overlap=200
):

    chunks = []

    start = 0

    while start < len(text):

        end = start + chunk_size

        chunk = text[start:end]

        chunks.append(chunk)

        start += (
            chunk_size - overlap
        )

    return chunks


def chunk_reranking(
    query,
    ranked_pages,
    top_k_chunks=8
):

    chunk_pairs = []

    chunk_metadata = []

    for page in ranked_pages:

        chunks = chunk_text(
            page["content"]
        )

        for chunk in chunks:

            chunk_pairs.append([
                query,
                chunk
            ])

            chunk_metadata.append({
                "url":
                    page["url"],
                "chunk":
                    chunk
            })

    scores = reranker.predict(
        chunk_pairs
    )

    ranked_chunks = []

    for meta, score in zip(
        chunk_metadata,
        scores
    ):

        ranked_chunks.append({
            **meta,
            "chunk_score":
                float(score)
        })

    ranked_chunks.sort(
        key=lambda x:
            x["chunk_score"],
        reverse=True
    )

    return ranked_chunks[
        :top_k_chunks
    ]


def compress_chunks(
    query,
    ranked_chunks
):

    compressed = []

    for chunk in ranked_chunks:

        prompt = f"""
        Extract ONLY information
        relevant to the query.

        QUERY:
        {query}

        CONTENT:
        {chunk["chunk"]}

        Return concise
        relevant information only.
        """

        response = llm.invoke(
            prompt
        )

        compressed.append({
            "url":
                chunk["url"],
            "compressed_content":
                response.content,
            "chunk_score":
                chunk[
                    "chunk_score"
                ]
        })

    return compressed


def token_budget_context(
    compressed_chunks,
    max_chars=12000
):

    total = 0

    selected = []

    for chunk in compressed_chunks:

        content = chunk[
            "compressed_content"
        ]

        if (
            total + len(content)
            > max_chars
        ):
            break

        selected.append(chunk)

        total += len(content)

    return selected


def reason_answer(
    query,
    compressed_chunks
):

    compressed_chunks = (
        token_budget_context(
            compressed_chunks
        )
    )

    context = ""

    citations = []

    for idx, chunk in enumerate(
        compressed_chunks
    ):

        citations.append({
            "source":
                idx + 1,
            "url":
                chunk["url"]
        })

        context += f"""
        SOURCE {idx + 1}

        WEB PAGE URL:
        {chunk["url"]}

        RETRIEVED WEB CONTENT:
        {chunk["compressed_content"]}

        ----------------
        """

    prompt = f"""
    You are an advanced AI research assistant.

    The SOURCES section below contains
    REAL web content retrieved from
    the internet.

    You MUST answer using ONLY
    the provided sources.

    DO NOT say:
    - you don't have internet access
    - you cannot browse the web
    - you cannot access real-time information

    The retrieved sources ALREADY contain
    the required web information.

    RULES:
    - prioritize recent information
    - combine evidence across sources
    - avoid hallucinations
    - avoid unsupported claims
    - synthesize naturally
    - answer directly
    - be concise but informative
    - if multiple sources agree,
      treat that as stronger evidence

    USER QUERY:
    {query}

    SOURCES:
    {context}

    Generate a grounded answer
    using the retrieved sources.
    """

    response = llm.invoke(
        prompt
    )

    return {
        "answer":
            response.content,
        "citations":
            citations
    }


def get_response(query):

    query_classified_json = (
        classify_query(query)
    )

    urls = get_urls(
        query,
        query_classified_json
    )

    urls = deduplicate_urls(
        urls
    )

    pages = asyncio.run(
        get_page_content(urls)
    )

    ranked_pages = (
        page_reranking(
            query,
            pages
        )
    )

    ranked_chunks = (
        chunk_reranking(
            query,
            ranked_pages
        )
    )

    compressed_chunks = (
        compress_chunks(
            query,
            ranked_chunks
        )
    )

    result = reason_answer(
        query,
        compressed_chunks
    )

    return {
        "query": query,
        "query_classification":
            query_classified_json,
        "answer":
            result["answer"],
        "citations":
            result["citations"]
    }
