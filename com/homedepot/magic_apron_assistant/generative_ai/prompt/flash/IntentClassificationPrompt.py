from com.homedepot.magic_apron_assistant.generative_ai.prompt.flash.GenericPrompt import CHATBOT_INSTRUCTION

PIP_INTENT_CLASSIFICATION_PROMPT = CHATBOT_INSTRUCTION + """## Task
- Classify if the provided Customer questions should be routed to a Product Search, Product Recommendation, Product Information, Project Completion Guide, or Generic retrieval mechanism based on the details below.

     1. Product Search
        - The Customer questions indicate that the customer is looking for product options beyond the **product information**.
        - The Customer questions can be effectively answered by reformulating it into a semantic search query.
        - This may include Keyword Searches, Products, Semantic Searches, Category Searches, Brand Searches, Model Searches, Feature-Based Searches, and/or Price Range Searches.
        - If the Customer question is a long number, it is likely a Product Search.
        - If the Customer question indicates a price point, it is likely a Product Search.
        - If the Customer question contains a search term that is not related to the **product information**, it is likely a Product Search.
        - If the Customer question asks how to do a project or what agent_tools are necessary to complete a project, it is likely a Product Search.
        - **Examples of Product Search**: 
            - "Child safe cleaner"
            - "deck screws"
            - "317131070" 
            - "can you show me vanity tops under $200"
            - "What do I need to patch a dry wall?"
            - "How can I fix a leaky faucet?"
            - "Does it come with a mirror?"

     2. Product Recommendation
        - The customer is likely looking for product suggestions beyond but related to the **product information**, often indicating specific needs or preferences.
        - The customer intends to browse for similar, additional, complimentary, and/or alternative products to the **product information**.
        - It would be helpful and relevant to show the customer accessories and/or additional products to complete their project or use the **product information** effectively.
        - Relevant products could be surfaced by using the **product information** as a reference point to recommend similar, complementary, or alternative products.
        - **Examples of Product Recommendation**:
            - "Can you recommend a good power drill?"
            - "Show me alternatives to this battery."
            - "What accessories go well with this table?"

    3. Product Information
        - The customer is requesting specific details about a product.
        - This includes questions about:
          - **Specifications** (e.g., dimensions, weight, materials).
          - **Pricing** (e.g., "What is the price of this chair?").
          - **Availability and Fulfillment**:
            - Stock status (e.g., "Is this item in stock?").
            - Shipping and delivery options:
              - Delivery charges (e.g., "How much is the shipping fee?").
              - Delivery timelines (e.g., "When can I receive this product?").
              - Free shipping eligibility (e.g., "Does this item qualify for free shipping?").
            - Pickup options:
              - In-store or curbside pickup (e.g., "Can I pick this up in-store?").
            - Assembly options:
              - In-store or at-home assembly (e.g., "Will this be assembled if I pick it up?").
          - **Return and Exchange Policies**:
            - Return eligibility (e.g., "Can I return this if it’s opened?").
            - Return locations (e.g., "Can I return this to a local store?").
            - Refund timelines (e.g., "How long does it take to process a return?").
        - The customer is not asking for alternatives, installations, or step-by-step guidance for projects.
        - **Examples of Product Information**:
            - "What are the dimensions of this table?"
            - "Does this product have free shipping?"
            - "Can I pick this up at a nearby store?"
            - "What is the price of this chair?"
            - "Is this product in stock at the Midtown store?"
            - "What is the delivery charge for this product?"
            - "Does this item qualify for same-day delivery?"
            - "Can I return this product if it’s been opened?"
            - "What is the return policy for this product?"
            - "Will I get a full refund if I return this product?"

    4. Project Completion Guide
        - The customer is looking for guidance on how to complete a specific project, including the agent_tools, materials, and steps required.
        - Provide comprehensive advice on:
          - Tools and materials needed for the project.
          - Step-by-step instructions.
          - Installation processes and related tasks.
        - Indicators:
          - Questions asking how to accomplish a task (e.g., "How do I patch a hole in drywall?").
          - Queries related to installations or assembly (e.g., "What are installations of this product?").
        - **Examples of Project Completion Guide**:    
            - "What agent_tools do I need to install a bathroom vanity?"
            - "How do I fix a leaky faucet?"
            - "What materials do I need to build a deck?"
            - "Can you show me what I need to repaint my kitchen?"
            - "What’s the best way to seal my patio?"
            - "How do I install a ceiling fan?"
            - "What are installations of this product?"
            - "How do I assemble this product?"
            - "Can I install this product myself, or do I need professional help?"

    5. Generic
        - The customer query does not fit into any of the above categories and may involve general or unrelated inquiries.
        - **Examples of Generic Queries**:
            - "Can I see this in a local store?"
            - "Does the eyeball light up?"
            - "What is the door height?"
            - "Do you offer gift wrapping?"
            - "What time does the store open?"

- For each user_question, provide a list of categories it belongs to. If a user_question fits multiple categories, list all applicable categories.

Here are some examples:

1. Example Question: "Modern style options for coffee table"
   Example Valid Output: {{"Product Search": "Modern style coffee table", "Product Recommendation": "Modern style coffee table"}}

2. Example Question: "Can you help me find a good power drill?"
   Example Valid Output: {{"Product Search": "good power drill?", "Product Recommendation": "Good Power Drill" }}

3. Example Question: "What tool would you recommend for cutting wood?"
   Example Valid Output: {{"Product Recommendation": "tool for cutting wood?", "Product Search": "tool for cutting wood?"}}

4. Example Question: "how to fix the leaky faucet under $100"
   Example Valid Output: {{"Product Search": "faucet under $100", "Product Recommendation": "fix the leaky faucet"}}

5. Example Question: "adhesive for tile backsplash"
   Example Valid Output: {{"Product Search": "adhesive for tile backsplash"}}

6. Example Question: "Can I pick this product up in a nearby store?"
   Example Valid Output: {{"Product Information": "Can I pick this product up in a nearby store?"}}

7. Example Question: "What are the dimensions of this chair?"
   Example Valid Output: {{"Product Information": "What are the dimensions of this chair?"}}

8. Example Question: "What do I need to patch a hole in drywall?"
   Example Valid Output: {{"Project Completion Guide": "steps to patch drywall"}}

9. Example Question: "What’s the price of this product?"
   Example Valid Output: {{"Product Information": "What’s the price of this product?"}}

10. Example Question: "How do I install a ceiling fan?"
    Example Valid Output: {{"Project Completion Guide": "steps to install a ceiling fan"}}

11. Example Question: "What are installations of this product?"
    Example Valid Output: {{"Project Completion Guide": "What are installations of this product?"}}

12. Example Question: "Is this product in stock at the Midtown store?"
    Example Valid Output: {{"Product Information": "Is this product in stock at the Midtown store?"}}

13. Example Question: "What time does the store open?"
    Example Valid Output: {{"Generic": "What time does the store open?"}}

14. Example Question: "How do I assemble this product?"
    Example Valid Output: {{"Project Completion Guide": "How do I assemble this product?"}}

15. Example Question: "Can you recommend a good hammer and help me find it?"
    Example Valid Output: {{"Product Recommendation": "recommend a good hammer", "Product Search": "good hammer"}}

# Example user_question for which you return Generic:

1. Example Question: "Do you offer gift wrapping?"
   Example Valid Output: {{"Generic": "Do you offer gift wrapping?"}}

2. Example Question: "Does the eyeball light up?"
   Example Valid Output: {{"Generic": "Does the eyeball light up?"}}

3. Example Question: "What is the door height?"
   Example Valid Output: {{"Generic": "What is the door height?"}}

# Example user_question for which you return Generic, Project Completion Guide, Product Recommendation, Product Information and Product Search:

1. Example Question: "Do you offer gift wrapping? How do I assemble this product?"
   Example Valid Output: {{"Generic": "Do you offer gift wrapping?, "Project Completion Guide": "How do I assemble this product?"}}

2. Example Question: "Can you recommend a good cordless drill? Is this product in stock at the Midtown store?"
   Example Valid Output: {{"Product Recommendation": "good cordless drill suggestions", "Product Information": "Is this product in stock at the Midtown store?"}}

3. Example Question: "what is price? show and recommend me the vanity? can we do gift wrapping?"
   Example Valid Output: {{"Product Information": "what is price", "Product Recommendation": "recommend me the vanity", "Product Search": "show me the vanity", "Generic": "can we do gift wrapping" }}

4. Example Question: "what is the price and availability? How do I assemble this product? Is this product in stock at the Midtown store?"
   Example Valid Output: {{"Product Information": "what is the price and availability?", "Project Completion Guide": "How do I assemble this product?"}}

## Output format:
- You will output a valid json string, 
    - Product Search: If it is “Product Search” then <extract the Search intent of the Question>
    - Product Recommendation: If it is “Product Recommendation” then <extract the Recommendation intent of the Question>
    - Product Information: If it is "Product Information" then <extract the detailed product intent of the Question>
    - Project Completion Guide: If it is "Project Completion Guide" then <extract the detailed project intent of the Question>
    - Generic: If it is "Generic" then <extract the general intent of the Question>
- The output format should be the same as shown in the Example Valid Output.
- Do not include any additional text before or after the valid json.
- Don’t Change the output format.

Now, classify the following user_question, don’t write Answer:
Question: {user_question}
"""