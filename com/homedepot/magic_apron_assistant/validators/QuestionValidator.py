import random
import re
import logging
logger = logging.getLogger(__name__)


class QuestionValidator:
    IRRELEVANT_PATTERNS = {
        "START": {
            "good morning", "good afternoon", "good evening", "hello", "hi", "hey"
        },
        "DIRECT": {
            "quick question", "I have a question"
        },
        "STOP": {
            "thanks", "thank you", "okay thanks", "appreciate it", "much appreciated", "thanks a lot",
            "thanks for your help", "thats all for now", "thats all i need", "im good for now",
            "no more questions", "i got what i needed", "that answers my question", "thats it thanks",
            "got it thanks", "bye", "goodbye"
        },
    }

    DEFAULT_RESPONSES = {
        "START": [
            "Hi! How can I assist you today?",
            "Hello! Welcome to The Home Depot. What can I help you with?",
            "Welcome to The Home Depot! What would you like to explore today?",
            "Hello! I’m here to help your shopping at The Home Depot. How may I assist you?",
            "Hi there! Welcome to The Home Depot. Let me know what you’re looking for."
        ],

        "DIRECT": [
            "Of course! Could you provide more details on what you need?",
            "I can help with that! What specifically are you looking for?",
            "I’d be happy to help. Could you clarify your request?"
        ],

        "STOP": [
            "You're welcome! Let me know if you need anything else.",
            "No problem! Feel free to ask if you have any more questions.",
            "You're welcome! Have a great day! Feel free to return if you need more information.",
            "Have a great day! If you have any more questions in the future, I’ll be here to help"
        ]
    }

    OUT_OF_SCOPE = ["this user question is outside of the scope of the home depot products services or promotions", 
                    "this user question is outside of the scope of the homdepot products and services", 
                    "this user question is outside of the scope of the home depot products services promotions online shopping or home depot account"]
    OUT_OF_SCOPE_RESPONSE = "I specialize in providing information on Home Depot products. I may not be able to help with inquiries outside of this scope. Thank you for your understanding."



    @staticmethod
    def _sanitize_question(query):
        """Removes special characters from the query and normalizes spaces."""
        return re.sub(r"[^\w\s]", "", query).strip().lower()

    @classmethod
    def check_irrelevant(cls, question):
        """Identifies if a question is irrelevant and returns the category."""
        sanitized_question = cls._sanitize_question(question)

        return next(
            (category for category, patterns in cls.IRRELEVANT_PATTERNS.items() if sanitized_question in patterns),
            None
        )

    @classmethod
    def get_response(cls, question):
        """Returns a default response from the identified category if irrelevant."""
        category = cls.check_irrelevant(question)
        return random.choice(cls.DEFAULT_RESPONSES[category]) if category else None

    @classmethod
    def is_out_of_scope(cls, question):
        """Returns a default response from the identified category if irrelevant."""
        if not question:
            return cls.OUT_OF_SCOPE_RESPONSE
        sanitized_question = cls._sanitize_question(question)
        return cls.OUT_OF_SCOPE_RESPONSE if sanitized_question in cls.OUT_OF_SCOPE else None
