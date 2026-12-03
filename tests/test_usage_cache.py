"""Provider-reported token total with prompt caching. Anthropic: input_tokens excludes the cached part, so
total_in = input_tokens + cache_creation_input_tokens + cache_read_input_tokens (stated by the research report,
checked here on synthetic SSE only; a live Anthropic stream was NOT measured). OpenAI-style prompt_tokens already
include the cached part: nothing is added (adding would double count)."""
import json

from kronos.usage import SideTap


def sse(*events):
    return b"".join(b"event: x\ndata: " + json.dumps(e).encode() + b"\n\n" for e in events)


def total(raw: bytes):
    t = SideTap()
    t.feed(raw)
    t.finish()
    return t.total(10**9)


def test_anthropic_stream_adds_cache_creation_and_read():
    raw = sse({"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_creation_input_tokens": 100,
                                                            "cache_read_input_tokens": 5000, "output_tokens": 1}}},
              {"type": "message_delta", "usage": {"output_tokens": 20}})
    assert total(raw) == (10 + 100 + 5000 + 20, "PROVIDER_REPORTED")


def test_anthropic_delta_may_repeat_cache_fields_without_double_counting():
    raw = sse({"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_creation_input_tokens": 100,
                                                            "cache_read_input_tokens": 5000, "output_tokens": 1}}},
              {"type": "message_delta", "usage": {"input_tokens": 10, "cache_creation_input_tokens": 100,
                                                  "cache_read_input_tokens": 5000, "output_tokens": 20}})
    assert total(raw)[0] == 5130


def test_anthropic_non_stream_body():
    raw = json.dumps({"usage": {"input_tokens": 3, "cache_read_input_tokens": 700, "output_tokens": 4}}).encode()
    assert total(raw) == (707, "PROVIDER_REPORTED")


def test_openai_style_prompt_tokens_already_include_the_cache():
    raw = sse({"choices": [], "usage": {"prompt_tokens": 5100, "completion_tokens": 20, "cache_creation_input_tokens": 50,
                                        "cached_tokens": 5000, "prompt_tokens_details": {"cached_tokens": 5000}}})
    assert total(raw) == (5120, "PROVIDER_REPORTED")


def test_missing_cache_fields_count_as_zero_not_as_missing_usage():
    raw = sse({"type": "message_start", "message": {"usage": {"input_tokens": 10, "output_tokens": 1}}},
              {"type": "message_delta", "usage": {"output_tokens": 7}})
    assert total(raw) == (17, "PROVIDER_REPORTED")
