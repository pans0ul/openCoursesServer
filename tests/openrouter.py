"""OpenRouter reasoning 示例：多轮请求中回传 reasoning_details。"""

import os

from openai import OpenAI

api_key = os.environ.get("OPENROUTER_API_KEY")
if not api_key:
    raise SystemExit("缺少环境变量 OPENROUTER_API_KEY（OpenRouter API Key）")

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=api_key,
)

model = "baidu/ernie-5.5-flash-preview:free"
extra_body = {
    "provider": {"only": ["baidu"], "allow_fallbacks": False},
    "reasoning": {"enabled": True},
}

question = "How many r's are in the word 'strawberry'?"

# First API call with reasoning
response = client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": question}],
    extra_body=extra_body,
)

# Extract the assistant message with reasoning_details
message = response.choices[0].message

# Preserve the assistant message with reasoning_details
messages = [
    {"role": "user", "content": question},
    {
        "role": "assistant",
        "content": message.content,
        "reasoning_details": message.reasoning_details,  # Pass back unmodified
    },
    {"role": "user", "content": "Are you sure? Think carefully."},
]

# Second API call - model continues reasoning from where it left off
response2 = client.chat.completions.create(
    model=model,
    messages=messages,
    extra_body=extra_body,
)

print(response2.choices[0].message.content)
