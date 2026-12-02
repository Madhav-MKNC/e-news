# LLM calls

from openai import OpenAI, RateLimitError as OpenAIRateLimitError, APIError
from groq import Groq, RateLimitError as GroqRateLimitError
import re
import json

import os
import config  # Loads .env with UTF-8/UTF-16 support before provider clients are built.

class GroqLLM:
    # model = "llama3-8b-8192"
    # model = "llama-3.3-70b-versatile"
    model = "openai/gpt-oss-120b"

    def __init__(self):
        self.api_key_turn = 0
        self.api_keys = [
            os.getenv("GROQ_API_KEY__1__BADHAT"), 
            os.getenv("GROQ_API_KEY__2__FSOCIETY"), 
            os.getenv("GROQ_API_KEY__3__ANITON"), 
            os.getenv("GROQ_API_KEY__4__MKNC_PNP"), 
            os.getenv("GROQ_API_KEY__5__SOUTH_OFFICE"), 
            os.getenv("GROQ_API_KEY__6__GAMH"), 
            os.getenv("GROQ_API_KEY__7__MADHAVAMPIRE"), 
            os.getenv("GROQ_API_KEY__8__FERB"), 
            os.getenv("GROQ_API_KEY__9__PHINEASE"), 
            os.getenv("GROQ_API_KEY__10__AKUMARK"), 
        ]
        self.api_keys = [key for key in self.api_keys if key]
        if not self.api_keys:
            raise ValueError("No Groq API keys found in environment variables.")
        self.api_key = self.api_keys[self.api_key_turn]
        self.client = Groq(api_key=self.api_key, timeout=60, max_retries=0)
        print(f"[Groq Init] Client initialized | Key index: {self.api_key_turn} | Key present: {bool(self.api_key)}")  # ADDED

    def get_llm_response(self, messages, model=model, _attempt=0):
        try:
            print(f"[Groq Request] Starting API call | Model: {model or self.model} | Key index: {self.api_key_turn} | Messages: {len(messages)}")  # ADDED

            response = self.client.chat.completions.create(
                model = model or self.model,
                messages = messages,
            )
            print(f"[Groq Response] API call completed | Finish reason: {response.choices[0].finish_reason}")  # ADDED

            output = response.choices[0].message.content.strip()
            print(f"[Groq Success] Output received | Length: {len(output)} characters")  # ADDED
            return output

        except GroqRateLimitError as RLE:
            print(f"[Groq Rate Limit] Key index {self.api_key_turn} | Error: {RLE}")  # ADDED
            if _attempt + 1 >= len(self.api_keys):
                return None
            self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
            self.api_key = self.api_keys[self.api_key_turn]
            self.client = Groq(api_key=self.api_key, timeout=60, max_retries=0)
            print(f"[Groq Retry] Switching to key index: {self.api_key_turn}")  # ADDED
            return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)

        except Exception as E:
            print(f"[error in groq.get_llm_response] {E}")
            print(f"[Groq Exception Type] {type(E).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
            if _attempt + 1 >= len(self.api_keys):
                return None
            self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
            self.api_key = self.api_keys[self.api_key_turn]
            self.client = Groq(api_key=self.api_key, timeout=60, max_retries=0)
            print(f"[Exception in groq.get_llm_response]: {E}\n\nAPI key turn: {self.api_key_turn}")
            return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)


class OpenRouterLLM:
    # OpenRouter uses the format "vendor/model-name"
    # model = "meta-llama/llama-3.3-70b-instruct"
    model = "google/gemma-4-26b-a4b-it:free"
    # model = "nvidia/nemotron-3.5-lightning:free"

    def __init__(self):
        self.api_key_turn = 0
        
        # Add your OpenRouter API keys here. You can easily add more if you get them.
        self.api_keys = [
            os.getenv("OPENROUTER_API_KEY__1__ANITON"), 
            os.getenv("OPENROUTER_API_KEY__1__GAMH"), 
        ]
        
        # Filter out any keys that might be missing in the .env file
        self.api_keys = [key for key in self.api_keys if key]
        
        if not self.api_keys:
            raise ValueError("No OpenRouter API keys found in environment variables.")
            
        self.base_url = "https://openrouter.ai/api/v1"
        self._set_client()
        print(f"[OpenRouter Init] Client initialized | Available keys: {len(self.api_keys)}")  # ADDED

    def _set_client(self):
        """Helper to initialize the OpenAI client with the current API key."""
        self.api_key = self.api_keys[self.api_key_turn]
        self.client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=60,
            max_retries=0
        )
        print(f"[OpenRouter Client] Client set | Key index: {self.api_key_turn}")  # ADDED

    def get_llm_response(self, messages, model=None, _attempt=0):
        try:
            print(f"[OpenRouter Request] Starting API call | Model: {model or self.model} | Key index: {self.api_key_turn} | Messages: {len(messages)}")  # ADDED

            response = self.client.chat.completions.create(
                model=model or self.model,
                messages=messages,
                extra_body={"reasoning": {"enabled": False}},
            )
            print(f"[OpenRouter Response] API call completed | Finish reason: {response.choices[0].finish_reason}")  # ADDED

            output = response.choices[0].message.content.strip()
            print(f"[OpenRouter Success] Output received | Length: {len(output)} characters")  # ADDED
            return output
            
        except (OpenAIRateLimitError, APIError) as e:
            print(f"[OpenRouter Error]: {e}")
            print(f"[OpenRouter Error Type] {type(e).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
            # Only rotate if we have more than 1 key
            if len(self.api_keys) > 1 and _attempt + 1 < len(self.api_keys):
                self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
                self._set_client()
                print(f"[Switching API Key] -> New key index: {self.api_key_turn}")
                return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)
            else:
                print("[Warning] No untried API keys remain for this request.")
                return None
                
        except Exception as e:
            print(f"[Unexpected Exception in get_llm_response]: {e}")
            print(f"[OpenRouter Exception Type] {type(e).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
            if len(self.api_keys) > 1 and _attempt + 1 < len(self.api_keys):
                self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
                self._set_client()
                print(f"[Switching API Key] -> New key index: {self.api_key_turn}")
                return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)
            else:
                print("[Warning] No untried API keys remain for this request.")
                return None


class IDK_LLM:
    """
    Nararouter.
    """

    model = "step-5-preview"

    def __init__(self):
        self.api_key_turn = 0
        
        # Add your NaraRouter API keys here. You can easily add more if you get them.
        self.api_keys = [
            os.getenv("NARAROUTER_API_KEY")
        ]
        
        # Filter out any keys that might be missing in the .env file
        self.api_keys = [key for key in self.api_keys if key]
        
        if not self.api_keys:
            raise ValueError("No NaraRouter API keys found in environment variables.")
            
        self.base_url = "https://router.bynara.id/v1"
        self._set_client()
        print(f"[NaraRouter Init] Client initialized | Available keys: {len(self.api_keys)}")  # ADDED

    def _set_client(self):
        """Helper to initialize the OpenAI client with the current API key."""
        self.api_key = self.api_keys[self.api_key_turn]
        self.client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=60,
            max_retries=0
        )
        print(f"[NaraRouter Client] Client set | Key index: {self.api_key_turn}")  # ADDED

    def get_llm_response(self, messages, model=None, _attempt=0):
        try:
            print(f"[NaraRouter Request] Starting API call | Model: {model or self.model} | Key index: {self.api_key_turn} | Messages: {len(messages)}")  # ADDED

            response = self.client.chat.completions.create(
                model=model or self.model,
                messages=messages,
                extra_body={"reasoning": {"enabled": False}},
            )
            print(f"[NaraRouter Response] API call completed | Finish reason: {response.choices[0].finish_reason}")  # ADDED

            output = response.choices[0].message.content.strip()
            print(f"[NaraRouter Success] Output received | Length: {len(output)} characters")  # ADDED
            return output
            
        except (OpenAIRateLimitError, APIError) as e:
            print(f"[NaraRouter Error]: {e}")
            print(f"[NaraRouter Error Type] {type(e).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
            # Only rotate if we have more than 1 key
            if len(self.api_keys) > 1 and _attempt + 1 < len(self.api_keys):
                self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
                self._set_client()
                print(f"[Switching API Key] -> New key index: {self.api_key_turn}")
                return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)
            else:
                print("[Warning] No untried API keys remain for this request.")
                return None
                
        except Exception as e:
            print(f"[Unexpected Exception in get_llm_response]: {e}")
            print(f"[NaraRouter Exception Type] {type(e).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
            if len(self.api_keys) > 1 and _attempt + 1 < len(self.api_keys):
                self.api_key_turn = (self.api_key_turn + 1) % len(self.api_keys)
                self._set_client()
                print(f"[Switching API Key] -> New key index: {self.api_key_turn}")
                return self.get_llm_response(messages=messages, model=model, _attempt=_attempt + 1)
            else:
                print("[Warning] No untried API keys remain for this request.")
                return None


# llm instance
llm = GroqLLM()
# llm = OpenRouterLLM()
# llm = IDK_LLM()


def extract_json_from_text(text: str) -> dict | list:
    print(f"[JSON Extraction] Starting | Input type: {type(text).__name__} | Input length: {len(text) if isinstance(text, str) else 'N/A'}")  # ADDED

    text = text.strip()
    print(f"[JSON Extraction] Stripped input | Length: {len(text)}")  # ADDED

    decoder = json.JSONDecoder()
    json_str = None

    for match in re.finditer(r"[\[{]", text):
        try:
            parsed_json, end = decoder.raw_decode(text, match.start())

            if isinstance(parsed_json, (dict, list)):
                json_str = text[match.start():end]
                print("[JSON Extraction] Found valid JSON object or array.")
                break

        except json.JSONDecodeError as e:
            raise ValueError("Invalid JSON format: Failed to parse JSON.") from e

    if json_str is None:
        print("[JSON Extraction Failed] No JSON object or array found in LLM output.")  # ADDED
        raise ValueError("Invalid JSON format: No JSON found.")

    try:
        parsed_json = json.loads(json_str)
        print(f"[JSON Extraction Success] Parsed successfully | Result type: {type(parsed_json).__name__} | Items: {len(parsed_json) if isinstance(parsed_json, (list, dict)) else 'N/A'}")  # ADDED
        return parsed_json
    except json.JSONDecodeError as e:
        print(f"[JSON Parsing Failed] {e.msg} | Line: {e.lineno} | Column: {e.colno}")  # ADDED
        print(f"[JSON Parsing Failed] Problematic JSON snippet: {json_str[max(0, e.pos-80):e.pos+80]}")  # ADDED
        raise ValueError("Invalid JSON format: Failed to parse JSON.")


if __name__ == "__main__":
    print("--- Testing LLM API Connection ---")

    # Test 1: Standard text response
    print("\n[1] Testing standard text generation...")
    test_messages_1 = [
        {"role": "user", "content": "Hello"}
    ]
    
    print("[Test 1] Sending request to LLM...")  # ADDED
    response_1 = llm.get_llm_response(messages=test_messages_1)
    
    if response_1:
        print(f"[Test 1 Success] Response received | Length: {len(response_1)} characters")  # ADDED
        print(f"Response: {response_1}")
    else:
        print("[Test 1 Failed] LLM returned None or an empty response.")  # ADDED
        print("Failed to get a response. Check your API key and network connection.")

    # Test 2: JSON extraction
    print("\n[2] Testing JSON generation and extraction...")
    test_messages_2 = [
        {
            "role": "user", 
            "content": "Give me a JSON array of 2 fictional users with 'id' and 'name' keys. Output ONLY the JSON inside ```json markdown fences."
        }
    ]
    
    print("[Test 2] Sending JSON generation request to LLM...")  # ADDED
    response_2 = llm.get_llm_response(messages=test_messages_2)
    
    if response_2:
        print(f"Raw LLM Output:\n{response_2}\n")
        try:
            print("[Test 2] Passing response to JSON extractor...")  # ADDED
            parsed_json = extract_json_from_text(response_2)
            print(f"Successfully Extracted JSON:")
            print(json.dumps(parsed_json, indent=4))
        except ValueError as e:
            print(f"[Test 2 Failed] JSON Extraction Failed: {e}")  # ADDED
            print(f"[Test 2 Error Type] {type(e).__name__}")  # ADDED
            import traceback; traceback.print_exc()  # ADDED
    else:
        print("[Test 2 Failed] LLM returned None or an empty response.")  # ADDED
        print("Failed to get a response for JSON test.")

