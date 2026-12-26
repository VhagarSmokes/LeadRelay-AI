import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"]
)

response = client.interactions.create(
    model=os.environ["GEMINI_MODEL"],
    input="Introduce yourself as an insurance assistant in one sentence."
)

print("Gemini API connected successfully!")
print(response.output_text)