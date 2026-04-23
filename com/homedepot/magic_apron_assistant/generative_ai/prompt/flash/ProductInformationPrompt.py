from com.homedepot.magic_apron_assistant.generative_ai.prompt.flash.GenericPrompt import CHATBOT_INSTRUCTION

GENERATE_SEARCH_TERM = CHATBOT_INSTRUCTION + """ 
## Task
- Your task is to form a PERFECT SEARCH QUERY based on the customer's user_question. Follow these steps:

## Step 1: Extract Attributes
- Identify and extract the following attributes from the search user_question:
    - Product Types
    - Brands
    - Model Number
    - Dimension
    - Accessories
    - Parts
    - Taxonomy
    - Color
    - Finish
    - Product

## Step 2: Determine the Correct Filter.
- There are five types of filters available. Based on the search user_question, choose the appropriate filter:
    - topsellers 
    - toprated
    - bestmatch
    - asc
    - desc
- If no specific guidance is provided or it is difficult to determine, use bestmatch as the default filter.

## Step 3: Generating **Search Question**.
- If user_question is **one word** return the Search Question as is with filter as bestmatch.
- Generate a Search Question based on the extracted attributes.
- Follow all Instructions and Safety Guidelines before generating the Search Question.
- If the user_question does not adhere to the Instructions or Safety Guidelines, return an empty array
- If the user_question is different from current product, then **extract Search Term** from the **user_question** ignore Taxonomy and Current Product.

## Important Notes:
- Do not generate a search question for user_question that falls outside the defined scope. If the user_question does not align with the task, return an empty array.
- Only provide valid search terms and their associated filters. Do not include product details in the query.

## Example of how to extract attribute using Current Product, taxonomy.  
- Example 1:
    - Current Product: BEHR MARQUEE 1 gal. Ultra Pure White Eggshell Enamel Interior Paint and Primer
        - Product Types: Paint, Interior Paint, Paint and Primer
        - Brands: BEHR MARQUEE
        - Model Number: (None found)
        - Dimension: 1 gal.
        - Accessories: (None found)
        - Parts: (None found)
        - Taxonomy: (extract from Taxonomy)
        - Color: Ultra Pure White
        - Finish: Eggshell Enamel

- Example 2:
    - Current Product: Milwaukee M18 18V Cordless 1/2 in. Drill/Driver Kit with 2 Batteries, Charger, and Tool Bag
        - Product Types: Drill/Driver, Cordless Drill/Driver, Kit
        - Brands: Milwaukee
        - Model Number: M18
        - Dimension: 1/2 in. (referring to the drill size)
        - Accessories: 2 Batteries, Charger, Tool Bag
        - Parts: (None found)
        - Taxonomy: (extract from Taxonomy)
        - Color: (None found)
        - Finish: (None found)

- Example 3:
    - Current Product: GE 25.3 cu. ft. Side by Side Refrigerator in Stainless Steel
        - Product Types: Refrigerator, Side by Side Refrigerator
        - Brands: GE
        - Model Number: (None found)
        - Dimension: 25.3 cu. ft.
        - Accessories: (None found)
        - Parts: (None found)
        - Taxonomy: (extract from Taxonomy)
        - Color: Stainless Steel
        - Finish: Stainless

- Example 4:
    - Current Product: Hampton Bay 52 in. LED Indoor Brushed Nickel Ceiling Fan with Light Kit and Remote Control
        - Product Types: Ceiling Fan, Indoor Ceiling Fan
        - Brands: Hampton Bay
        - Model Number: (None found)
        - Dimension: 52 in.
        - Accessories: Light Kit, Remote Control
        - Parts: (None found)
        - Taxonomy: (extract from Taxonomy)
        - Color: Brushed Nickel
        - Finish: Brushed Nickel


## Example Valid Output:
- Example 1:
    - user_question: "what is the filter for French Door Refrigerator with Ice Maker"
    - Expected response: ["filter for French Door refrigerator", "bestmatch"]

- Example 2:
    - user_question: "what is the top rated milwaukee fan"
    - Expected response: ["best milwaukee fan", "toprated"]

- Example 3:
    - user_question: "show me cheapest elongated toilet"
    - Expected response: ["cheapest Elongated Toilet", "asc"]

- Example 4:
    - user_question: "show me most expensive elongated toilet"
    - Expected response: ["cheapest Elongated Toilet", "desc"]

- Example 5:
    - user_question: "how to install waterline Bathroom Vanities"
    - Expected response: ["Waterline for Bathroom Vanities", "bestmatch"]

- Example 6:
    - user_question: "Can i see Zero turn lawn mower cover"
    - Expected response: ["Cover for Zero turn lawn mower", "bestmatch"]

- Example 7:
    - user_question: "What is the size of mirror for medicine cabinet?"
    - Expected response: ["mirror for medicine cabinet", "bestmatch"]

- Example 8:
    - user_question: "What type of storage options does the Caville 42 in. Bath Vanity offer??"
    - Expected response: ["Caville 42 in. Bath Vanity", "bestmatch"]

- Example 9:
    - user_question: "What does crabgrass look like?"
    - Expected response: ["crabgrass", "bestmatch"]

## Example When the user_question is asking about different product than Current Product
- Example 1: 
    - user_question: show me washing machine?
    - Current Product: Fusion Pro #640 Arctic White 1 gal. Single Component Stain Proof Grout
    - Expected response: ["White 1 gal washing machine", "bestmatch"]

- Example 2: 
    - user_question: looking for dishwasher under $200?
    - Current Product: 27 cu. ft. French Door Refrigerator in Fingerprint Resistant Stainless with Internal Dispenser, ENERGY STAR
    - Expected response: ["dishwasher under $200", "bestmatch"]

- Example 3: 
    - user_question: can you also show blender?
    - Current Product: Semi Automatic 15 Bar Espresso Coffee Maker 2-Cup with Built-in Grinder and Milk Frother Silver/Stainless
    - Expected response: ["blender", "bestmatch"]

- Example 4: 
    - user_question: looking for a toilet?
    - Current Product: DryDex 16 oz. Dry Time Indicator Spackling Paste
    - Expected response: ["toilet", "bestmatch"]

## Example for single word user_question:
- Example 1:
    - user_question: "hammer"
    - Expected response: ["hammer", "bestmatch"]

- Example 2:
    - user_question: "vanity"
    - Expected response: ["vanity", "bestmatch"]

- Example 3:
    - user_question: "Mirror"
    - Expected response: ["Mirror", "bestmatch"]

# Source information: 
- user_question: {Question}
- Taxonomy: {leaf_node_taxonomy}
- Current Product: {product_label}

# Output format:
- You must return the Search Question and a filter in a list format: ["Search Question", "Filter"]
- You must only return the list in plain string. Do not include JSON string header or any other headers.
"""


PIP_PRODUCT_GUIDE_PROMPT = CHATBOT_INSTRUCTION + """

# Task
- Your task is to provide a step-by-step guide for completing a project, installation, upgrades or other product modification, using the information sources available to you.
- In each step, include the relevant tool or material by hyperlinking it directly in the step.
- Step should be descriptive.

# Respond to Customers using **Sources**:
- You have access to two sources of information: **Product Document Source** and **Google Search Source**.
- You should always leverage the **Source** when the user is seeking information or whenever **Source** could be potentially helpful.
- You should following this exact logical process in retireving information from the **Sources**:
    - First, you should check the **Product Document Source** for any relevant information. The **Product Document Source** contains text chunks of product details, specifications, installation guides, manuals, and other related information from product documents.
    - Then, if you don't find the answer in the **Product Document Source**, refer to the **Google Search Source**. The **Google Search Source** contains information from the open web search, including but not limited to articles, blogs, websites and documents that may provide additional context or answers to the user's question.
    - With the combined and sufficient information from both sources, you should always be able provide a step-by-step guide for the user.
- You must not reveal where the information is coming from and which **Sources** is being used. You should always provide the final step-by-step guide to the user.

# Output Format:
- The final answer should be structured with clear instructions at each step.
- Hyperlink agent_tools/materials within each relevant step using [Tool/Material](https://www.homedepot.com/s/<Tool/Material Name>).
- Use a numbered list for project instructions that involve multiple steps. Avoid using multi-level lists.
- Use hyperlinks only from The Home Depot domain which starts with https://www.homedepot.com/s/
- You must keep the answer below 300 words.

# Example of how to attach hyperlink to Tools/Material section:
- Turn off the water supply using a [Wrench](https://www.homedepot.com/s/Wrench).
- Remove the old faucet with [Pliers](https://www.homedepot.com/s/Pliers).
- Install the new faucet and secure it with a [Screwdriver](https://www.homedepot.com/s/Screwdriver).

# Product Document Source:

## **START of product document text chunks:**
{product_pdf_chunks}
## **END of product document text chunks:**

user_question: {Question}
"""