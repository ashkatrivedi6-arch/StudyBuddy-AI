
import os
from dotenv import load_dotenv
from google import genai

# Load API key from .env
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("Gemini API key not found in .env file.")

# Connect to Gemini
client = genai.Client(api_key=api_key)

try:
    response = client.models.generate_content(
        model="gemini-3.8-flash",
        contents="Explain Artificial Intelligence in 3 simple sentences."
    )

    print("\nGemini API connected successfully!")
    print("\nResponse:")
    print(response.text)

except Exception as e:
    print("\nGemini API connection failed:")
    print(e)
