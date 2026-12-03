"""Run the business teacher in a terminal."""

from config import load_config
from services.llm_service import ChatError, Conversation, generate_reply


def main() -> None:
    """Read questions and handle local conversation commands."""
    load_config()
    history: Conversation = []
    print("AI Business Teacher is ready. Use /clear or /exit.")
    while True:
        try:
            question = input("\nYou: ")
            command = question.strip().lower()
            if command == "/exit":
                break
            if command == "/clear":
                history.clear()
                print("Conversation cleared.")
                continue
            reply = generate_reply(question, history)
        except (EOFError, KeyboardInterrupt):
            break
        except (ChatError, ValueError) as error:
            print(f"Error: {error}")
        else:
            print(f"Assistant: {reply}")
    print("\nGoodbye.")


if __name__ == "__main__":
    main()
