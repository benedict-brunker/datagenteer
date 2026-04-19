import time


def invoke_with_retry(llm, messages, max_retries=3):
    """Invoke LLM with exponential backoff on rate limit errors."""
    last_exception = None
    for attempt in range(max_retries):
        try:
            return llm.invoke(messages)
        except Exception as e:
            if "429" in str(e) or "rate_limit" in str(e).lower():
                last_exception = e
                wait_time = 2 ** attempt
                print(f"\033[93m[RATE_LIMIT] Attempt {attempt + 1}/{max_retries}, retrying in {wait_time}s...\033[0m")
                time.sleep(wait_time)
            else:
                raise
    raise Exception("Rate limit exceeded after max retries") from last_exception
