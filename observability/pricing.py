"""
Per-token prices, USD per million tokens, from Groq's model pages
(console.groq.com/docs/model/<id>, read 2026-10-09). Cached input is the
prompt-cache price: Groq caches a repeated prompt prefix automatically on the
gpt-oss models and bills those tokens at half the input price.
"""

PRICES = {
    # model: (input, cached input, output)
    "openai/gpt-oss-120b": (0.15, 0.075, 0.60),
    "openai/gpt-oss-20b": (0.075, 0.037, 0.30),
    "qwen/qwen3.8-27b": (0.80, 0.80, 4.00),  # no cache price listed: priced as uncached
}


def cost_usd(model, input_tokens, output_tokens, cached_tokens=0):
    price_in, price_cached, price_out = PRICES.get(model, PRICES["openai/gpt-oss-120b"])
    uncached = max(input_tokens - cached_tokens, 0)
    return (uncached * price_in + cached_tokens * price_cached + output_tokens * price_out) / 1_000_000
