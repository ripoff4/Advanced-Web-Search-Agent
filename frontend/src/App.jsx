export default function App() {
  return (
    <div className="min-h-screen bg-black text-white flex items-center justify-center p-6">
      <div className="w-full max-w-5xl">
        <div className="mb-8 text-center">
          <h1 className="text-5xl font-bold tracking-tight mb-3 bg-gradient-to-r from-pink-500 to-yellow-500 bg-clip-text text-transparent">
            AI Web Search
          </h1>
          <p className="text-zinc-400 text-lg">
            Retrieval • Reranking • Compression • Reasoning
          </p>
        </div>

        <SearchUI />
      </div>
    </div>
  )
}

import { useState } from "react"

function SearchUI() {

  const [query, setQuery] = useState("")
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState("")


  async function handleSearch() {

    if (!query.trim()) return

    try {

      setLoading(true)
      setError("")
      setResult(null)

      const response = await fetch(
        "http://127.0.0.1:8000/search",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            query
          })
        }
      )

      const data = await response.json()

      if (!data.success) {
        throw new Error(data.error)
      }

      setResult(data.data)

    } catch (err) {

      setError(err.message)

    } finally {

      setLoading(false)
    }
  }


  return (
    <div>

      <div className="bg-zinc-900 border border-zinc-800 rounded-3xl p-4 shadow-2xl">

        <div className="flex flex-col md:flex-row gap-3">

          <textarea
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask anything... latest AI breakthroughs, trending AI agents, IPL 2022 winner..."
            className="w-full min-h-[120px] bg-zinc-950 border border-zinc-800 rounded-2xl p-4 text-white outline-none resize-none focus:border-pink-500 transition"
          />

          <button
            onClick={handleSearch}
            disabled={loading}
            className="bg-gradient-to-r from-pink-500 to-yellow-500 text-black font-semibold rounded-2xl px-8 py-4 h-fit hover:scale-105 transition disabled:opacity-50 disabled:hover:scale-100"
          >
            {
              loading
                ? "Searching..."
                : "Search"
            }
          </button>

        </div>
      </div>


      {
        error && (
          <div className="mt-6 bg-red-500/10 border border-red-500/20 text-red-400 rounded-2xl p-4">
            {error}
          </div>
        )
      }


      {
        result && (
          <div className="mt-8 space-y-6">

            <div className="bg-zinc-900 border border-zinc-800 rounded-3xl p-6">

              <div className="flex flex-wrap gap-3 mb-6">

                <span className="bg-pink-500/20 text-pink-300 px-4 py-2 rounded-full text-sm border border-pink-500/20">
                  Category: {result.query_classification.category}
                </span>

                <span className="bg-yellow-500/20 text-yellow-300 px-4 py-2 rounded-full text-sm border border-yellow-500/20">
                  Time Range: {
                    result.query_classification.time_range || "None"
                  }
                </span>

              </div>


              <div>
                <h2 className="text-2xl font-bold mb-4">
                  Answer
                </h2>

                <div className="text-zinc-300 whitespace-pre-wrap leading-8 text-[16px]">
                  {result.answer}
                </div>
              </div>

            </div>


            <div className="bg-zinc-900 border border-zinc-800 rounded-3xl p-6">

              <h2 className="text-2xl font-bold mb-6">
                Citations
              </h2>

              <div className="space-y-4">

                {
                  result.citations.map((citation, index) => (
                    <a
                      key={index}
                      href={citation.url}
                      target="_blank"
                      rel="noreferrer"
                      className="block bg-zinc-950 border border-zinc-800 hover:border-pink-500/40 rounded-2xl p-4 transition"
                    >

                      <div className="flex items-center gap-3 mb-2">

                        <div className="w-8 h-8 rounded-full bg-gradient-to-r from-pink-500 to-yellow-500 flex items-center justify-center text-black font-bold text-sm">
                          {citation.source}
                        </div>

                        <p className="text-zinc-200 font-medium break-all">
                          {citation.url}
                        </p>

                      </div>

                    </a>
                  ))
                }

              </div>

            </div>

          </div>
        )
      }

    </div>
  )
}
