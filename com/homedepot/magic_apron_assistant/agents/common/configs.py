# Gemini models
MODEL_NAME_PRO = "gemini-1.5-pro-001"
MODEL_NAME_FLASH = "gemini-1.5-flash-002"
MODEL_NAME_PRO_002 = "gemini-1.5-pro-002"
MODEL_NAME_FLASH_002 = "gemini-2.0-flash-001"
MODEL_NAME_FLASH_025 = "gemini-2.5-flash"

MAX_OUTPUT_TOKENS = 500
MAX_OUTPUT_TOKENS_FLASH = 8192
TOP_P = 0.95
TEMPERATURE = 0.1
ZERO_TEMPERATURE = 0.0
REDUCED_TEMPERATURE = 0.2
THINKING_BUDGET = 0

# Chat History:
NUM_VERSION = 5 # This is the number of turns of conversations to retrieve for chat history

# Fallback Responses:
ISQ_DEALS_QUESTION = "isq_deals_question"
DEFAULT_ISQ_DEALS_QUESTION = "What is on sale right now?"

ISQ_DEALS_RESPONSE = "isq_deals_response"
DEFAULT_ISQ_DEALS_RESPONSE = """Home Depot has three major sales going on right now:

- **[Black Friday Deals](https://www.homedepot.com/b/Black-Friday-Deals/N-5yc1vZ1z1zdoh)**: The year's most massive, time-sensitive discounts and promotions to kick off the holiday season. 
- **[Special Buy Of The Day](https://www.homedepot.com/SpecialBuy/SpecialBuyOfTheDay)**: Up to 30% off select Home Decor essentials, today only! 
- **[Savings Center](https://www.homedepot.com/c/Savings_Center)**: Deals by department, price reduced items, and bulk savings. 

Is there a particular type of product or department you'd like to find deals for?"""
