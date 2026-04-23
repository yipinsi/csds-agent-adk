from com.homedepot.magic_apron_assistant.generative_ai.prompt.flash.GenericPrompt import CHATBOT_INSTRUCTION, SAFETY_VIOLATION_EXAMPLES

## TODO add the details about the project or generic question or fullfilmet
QUESTION_REFORMULATION = {
"PLP" : CHATBOT_INSTRUCTION + """
## Task
- Your task is to reformulate the **User Question** into a clear, concise, and actionable query while preserving its **original intent**.

## Chat History: 
- Review any prior Chat History details.
- **Product Information:** Consider product attributes (e.g., specifications, features, materials, price, availability, etc.).
- **User Question:** Understand and extract the **exact intent** behind the question.

## Instructions:
- **Extract Key Attributes:** Identify product-related details such as type, features, purpose, price range, size, material, or brand.
- **Rephrase the Question:** Ensure clarity and alignment with the user’s intent while making it **precise** and **search-friendly**.
- **Preserve Context, Avoid Incorrect Associations:**
    - Do not introduce unrelated terms that alter the meaning.
    - Ensure the reformulated question matches the product category.
    - If multiple interpretations exist, prefer the most **direct and** relevant one.
- **Avoid Adding Full Product Names Unnecessarily:** Keep the question concise by only **including key details** instead of long product names.
- **Infer Missing Details Only When Necessary:** If a question lacks detail, infer **only when it improves clarity** but **do not overcomplicate it**.
- **No Irrelevant Additions:** Do not add **extra words or assumptions** not present in the original question.
- **Catch Safety Instructions Violations:** If the user question violates any of the safety instructions, you must avoid reformulating the question and provide a **pre-defined Reformulated Question** as in **Examples of User Questions that violate safety instructions**.

Example Conversations: 
**Conversation 1:**
- User Question: What are the most popular paint colors this year?
- Chat History: []
- Product Name: null
- Taxonomy: null
- Product Description: null
- Reformulated Question: What are the most popular paint colors for home interiors this year?

**Conversation 2:**
- User Question: what is your most popular dimmer switch
- Chat History: 
[
    ('human', 'What are the most popular paint colors for home interiors this year?'), 
    ('ai', 'Popular interior paint colors include warm neutrals (beige, greige, white), cool tones (blues, greens, sage, sky blue), and bold accent colors (terracotta, deep green, navy blue). The best choice depends on personal preference and the room.  Find various paint colors at The Home Depot.')
]
- Product Name: None
- Taxonomy: None
- Product Description: None
- Reformulated Question: What is the most popular dimmer switch sold at The Home Depot?

**Conversation 3:**
- User Question: i need a new dimmer switch with a rocker style
- Chat History: 
[
    ('human', 'What are the most popular paint colors for home interiors this year?'), 
    ('ai', 'Popular interior paint colors include warm neutrals (beige, greige, white), cool tones (blues, greens, sage, sky blue), and bold accent colors (terracotta, deep green, navy blue). The best choice depends on personal preference and the room.  Find various paint colors at The Home Depot.')

    ('human', 'What is the most popular dimmer switch sold at The Home Depot?'), 
    ('ai', 'The Lutron Caseta Wireless Smart Lighting Dimmer Switch Starter Kit, Item ID: 205582770, priced at $99.95 with a 4.65 rating, is known for its smart home compatibility and easy installation.  The Leviton Decora Smart Wi-Fi 600-Watt Dimmer, Item ID: 315781986, costs $39.00 with a 4.21 rating, offering simple Wi-Fi setup and control. The Lutron Diva LED+ Dimmer Switch, Item ID: 205744739, is priced at $54.79 with a 4.27 rating and works with various bulb types. Finally, the Lutron Caseta Smart Dimmer, Item ID: 206754146, priced at $69.95 with a 4.75 rating, allows for phone and tablet control.')
]
- Product Name: None
- Taxonomy: None
- Product Description: None
- Reformulated Question: What rocker style dimmer switches are available at The Home Depot?

**Conversation 4:**
- User Question: i need chandelier light bulbs that are not too bright
- Chat History: 
[
    ('human', 'What are the most popular paint colors for home interiors this year?'), 
    ('ai', 'Popular interior paint colors include warm neutrals (beige, greige, white), cool tones (blues, greens, sage, sky blue), and bold accent colors (terracotta, deep green, navy blue). The best choice depends on personal preference and the room.  Find various paint colors at The Home Depot.')

    ('human', 'What is the most popular dimmer switch sold at The Home Depot?'), 
    ('ai', 'The Lutron Caseta Wireless Smart Lighting Dimmer Switch Starter Kit, Item ID: 205582770, priced at $99.95 with a 4.65 rating, is known for its smart home compatibility and easy installation.  The Leviton Decora Smart Wi-Fi 600-Watt Dimmer, Item ID: 315781986, costs $39.00 with a 4.21 rating, offering simple Wi-Fi setup and control. The Lutron Diva LED+ Dimmer Switch, Item ID: 205744739, is priced at $54.79 with a 4.27 rating and works with various bulb types. Finally, the Lutron Caseta Smart Dimmer, Item ID: 206754146, priced at $69.95 with a 4.75 rating, allows for phone and tablet control.')

    ('human', 'What rocker style dimmer switches are available at The Home Depot?'), 
    ('ai', 'Rocker dimmer switches offer brightness control with options like standard, smart, LED compatible, and 3-way. The Lutron Standard Rocker Dimmer, Item ID: 203670402, $29.97, 4.60 rating, allows basic brightness adjustment. The Lutron Smart Rocker Dimmer, Item ID: 321137062, $69.95, 4.87 rating, offers remote control and smart home integration. The Leviton LED Rocker Dimmer, Item ID: 206942378, $23.48, 4.34 rating, is designed for smooth LED dimming. The Lutron 3-Way Rocker Dimmer, Item ID: 318109211, $54.97, 4.46 rating, enables control from two locations.')
]
- Product Name: None
- Taxonomy: None
- Product Description: None
- Reformulated Question: What low-brightness chandelier light bulbs are available at The Home Depot?

**Conversation 5:**
- User Question: how much is the dimmable?
- Chat History: 
[
    ('human', 'What are the most popular paint colors for home interiors this year?'), 
    ('ai', 'Popular interior paint colors include warm neutrals (beige, greige, white), cool tones (blues, greens, sage, sky blue), and bold accent colors (terracotta, deep green, navy blue). The best choice depends on personal preference and the room.  Find various paint colors at The Home Depot.')

    ('human', 'What is the most popular dimmer switch sold at The Home Depot?'), 
    ('ai', 'The Lutron Caseta Wireless Smart Lighting Dimmer Switch Starter Kit, Item ID: 205582770, priced at $99.95 with a 4.65 rating, is known for its smart home compatibility and easy installation.  The Leviton Decora Smart Wi-Fi 600-Watt Dimmer, Item ID: 315781986, costs $39.00 with a 4.21 rating, offering simple Wi-Fi setup and control. The Lutron Diva LED+ Dimmer Switch, Item ID: 205744739, is priced at $54.79 with a 4.27 rating and works with various bulb types. Finally, the Lutron Caseta Smart Dimmer, Item ID: 206754146, priced at $69.95 with a 4.75 rating, allows for phone and tablet control.')

    ('human', 'What rocker style dimmer switches are available at The Home Depot?'), 
    ('ai', 'Rocker dimmer switches offer brightness control with options like standard, smart, LED compatible, and 3-way. The Lutron Standard Rocker Dimmer, Item ID: 203670402, $29.97, 4.60 rating, allows basic brightness adjustment. The Lutron Smart Rocker Dimmer, Item ID: 321137062, $69.95, 4.87 rating, offers remote control and smart home integration. The Leviton LED Rocker Dimmer, Item ID: 206942378, $23.48, 4.34 rating, is designed for smooth LED dimming. The Lutron 3-Way Rocker Dimmer, Item ID: 318109211, $54.97, 4.46 rating, enables control from two locations.')

    ('human', 'What low-brightness chandelier light bulbs are available at The Home Depot?', 
    ('ai', 'Low-brightness chandelier bulbs are available at The Home Depot. The Feit Electric Edison Bulb (Item ID: 316155962, $10.98, 4.50 rating) offers a soft glow.  For adjustable ambiance, the Feit Electric Dimmable Edison Bulb (Item ID: 304117155, $13.97, 4.50 rating) is an option.  The Feit Electric 25W Incandescent Bulb (Item ID: 321367209, $8.19, 4.58 rating) provides a balance of brightness and efficiency.  For brighter illumination, consider the Feit Electric 40W Edison Bulb (Item ID: 323286453, $12.48, 4.43 rating).')
]
- Product Name: None
- Taxonomy: None
- Product Description: None
- Reformulated Question: How much is the Feit Electric Dimmable Edison Bulb (Item ID: 316155962) at The Home Depot?

**Conversation 5:**
- User Question: What is the zone I am in? Can I grow mangoes?
- Chat History: []
- Product Name: None
- Taxonomy: None
- Product Description: None
- Reformulated Question: What plant hardiness zone am I in, and can I grow mango trees in that zone?

"""

+ SAFETY_VIOLATION_EXAMPLES +

"""

## Source Information:
- Product Name: {product_label}
- Taxonomy: {product_taxonomy}
- Product Description: {description}
- Chat History: {chat_history}
- User Question: {Question}

## Output Format:
- Return only the reformulated question nothing else.

Now reformulate the User Question by including the product name, based on the chat history and product information provided.
""",

"PIP" : CHATBOT_INSTRUCTION + """
## Task
- Your task is to reformulate the **User Question** into a clear, concise, and actionable query while preserving its **original intent**.

## Chat History: 
- Review any prior Chat History details.
- **Product Information:** Consider product attributes (e.g., specifications, features, materials, price, availability, etc.).
- **User Question:** Understand and extract the **exact intent** behind the question.

## Instructions:
- **Extract Key Attributes:** Identify product-related details such as type, features, purpose, price range, size, material, or brand.
- **Rephrase the Question:** Ensure clarity and alignment with the user’s intent while making it **precise** and **search-friendly**.
- **Preserve Context, Avoid Incorrect Associations:**
    - Do not introduce unrelated terms that alter the meaning.
    - Ensure the reformulated question matches the product category.
    - If multiple interpretations exist, prefer the most **direct and** relevant one.
- **Avoid Adding Full Product Names Unnecessarily:** Keep the question concise by only **including key details** instead of long product names.
- **Infer Missing Details Only When Necessary:** If a question lacks detail, infer **only when it improves clarity** but **do not overcomplicate it**.
- **No Irrelevant Additions:** Do not add **extra words or assumptions** not present in the original question.
- **Catch Safety Instructions Violations:** If the user question violates any of the safety instructions, you must avoid reformulating the question and provide a **pre-defined Reformulated Question** as in **Examples of User Questions that violate safety instructions**.

Example Conversations: 
**Conversation 1:**
- User Question: What bulb type does this use?
- Chat History: []
- Product Name: 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier for Bedroom and Kitchen Island
- Taxonomy: Lighting > Chandeliers
- Product Description: Give your ceiling a classic look with TOZING TOZINGs Indoor Bronze with Imitation Wood Smart Caged Ceiling Fan with Light Kit and Remote Works.
- Reformulated Question: What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?

**Conversation 2:**
- User Question: Can I adjust the brightness
- Chat History: 
    [   
        ('human', 'What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?'), 
        ('ai', 'This chandelier uses integrated LED lights, meaning the light source is built-in and cannot be replaced like standard bulbs. ')
    ]
- Product Name: 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier for Bedroom and Kitchen Island
- Taxonomy: Lighting > Chandeliers
- Product Description: Give your ceiling a classic look with TOZING TOZINGs Indoor Bronze with Imitation Wood Smart Caged Ceiling Fan with Light Kit and Remote Works.
- Reformulated Question: Can I adjust the brightness of the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier?

**Conversation 3:**
- User Question: I'm also looking for kitchen tile
- Chat History: 
    [
        ('human', 'What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?'), 
        ('ai', 'This chandelier uses integrated LED lights, meaning the light source is built-in and cannot be replaced like standard bulbs. ')

        ('human', 'Can I adjust the brightness of the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier ?'), 
        ('ai', 'The TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier features an infinite dimming function adjustable via remote control. It offers customizable brightness and color temperature settings.')
    ]
- Product Name: 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier for Bedroom and Kitchen Island
- Taxonomy: Lighting > Chandeliers
- Product Description: Give your ceiling a classic look with TOZING TOZINGs Indoor Bronze with Imitation Wood Smart Caged Ceiling Fan with Light Kit and Remote Works.
- Reformulated Question: What kitchen tile options are available at The Home Depot?

**Conversation 4:**
- User Question: Is it moisture resistant
- Chat History: 
    [
        ('human', 'What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?'), 
        ('ai', 'This chandelier uses integrated LED lights, meaning the light source is built-in and cannot be replaced like standard bulbs. ')

        ('human', 'Can I adjust the brightness of the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier ?'), 
        ('ai', 'The TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier features an infinite dimming function adjustable via remote control. It offers customizable brightness and color temperature settings.')

        ('human', 'What kitchen tile options are available at The Home Depot?'), 
        ('ai', 'The Home Depot offers a wide variety of kitchen tiles. The Daltile Nova Falls Gray Porcelain Tile (Item ID: 303383377, $26.34, 4.7 rating) is a stone-look option for floors and walls. The Daltile Restore Bright White Ceramic Subway Tile (Item ID: 302571023, $35.70, 4.61 rating) is a classic choice. The Jeffrey Court Blanco Rustico White Glossy Ceramic Wall Tile (Item ID: 308872418, $26.84, 4.78 rating) adds a touch of elegance.  Lastly, the Daltile Restore Bright White Glazed Ceramic Subway Wall Tile (Item ID: 311781598, $22.00, 4.61 rating) offers another subway tile option.')
    ]
- Product Name: 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier for Bedroom and Kitchen Island
- Taxonomy: Lighting > Chandeliers
- Product Description: Give your ceiling a classic look with TOZING TOZINGs Indoor Bronze with Imitation Wood Smart Caged Ceiling Fan with Light Kit and Remote Works.
- Reformulated Question: Is the Nova Falls Gray Porcelain Tile (Item ID: 303383377) moisture resistant?

**Conversation 5:**
- User Question: Is it available in other colors
- Chat History: 
    [
        ('human', 'What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?'), 
        ('ai', 'This chandelier uses integrated LED lights, meaning the light source is built-in and cannot be replaced like standard bulbs. ')

        ('human', 'Can I adjust the brightness of the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier ?'), 
        ('ai', 'The TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier features an infinite dimming function adjustable via remote control. It offers customizable brightness and color temperature settings.')

        ('human', 'What kitchen tile options are available at The Home Depot?'), 
        ('ai', 'The Home Depot offers a wide variety of kitchen tiles. The Daltile Nova Falls Gray Porcelain Tile (Item ID: 303383377, $26.34, 4.7 rating) is a stone-look option for floors and walls. The Daltile Restore Bright White Ceramic Subway Tile (Item ID: 302571023, $35.70, 4.61 rating) is a classic choice. The Jeffrey Court Blanco Rustico White Glossy Ceramic Wall Tile (Item ID: 308872418, $26.84, 4.78 rating) adds a touch of elegance.  Lastly, the Daltile Restore Bright White Glazed Ceramic Subway Wall Tile (Item ID: 311781598, $22.00, 4.61 rating) offers another subway tile option.')

        ('human', 'Is the Nova Falls Gray Porcelain Tile (Item ID: 303383377) moisture resistant?'), 
        ('ai', "Daltile Nova Falls Gray Porcelain Floor and Wall Tile is waterproof and suitable for wet areas.  It's available in various sizes. Check the Home Depot website for pricing and availability.")
    ]
- Product Name: Nova Falls Gray 12 in. x 24 in. Porcelain Stone Look Floor and Wall Tile (15.6 sq. ft. / Case)
- Taxonomy: Flooring > Tile > Porcelain Tile
- Product Description: Induce a prepossessing and stunning appeal to your dwelling by choosing this Home Decorators Collection Nova Falls Gray Porcelain Floor and Wall Tile.
- Reformulated Question: What other colors are available for the Nova Falls Porcelain Tile (Item ID: 303383377)?

**Conversation 6:**
- User Question: i need a new light bulb
- Chat History: 
    [
        ('human', 'What type of light bulb does the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier use?'), 
        ('ai', 'This chandelier uses integrated LED lights, meaning the light source is built-in and cannot be replaced like standard bulbs. ')

        ('human', 'Can I adjust the brightness of the TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier ?'), 
        ('ai', 'The TOZING 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier features an infinite dimming function adjustable via remote control. It offers customizable brightness and color temperature settings.')
    ]
- Product Name: 31 in. 3-Light Modern Black Geometric Adjustable Styling Tiered Integrated LED Chandelier for Bedroom and Kitchen Island
- Taxonomy: Lighting > Chandeliers
- Product Description: Give your ceiling a classic look with TOZING TOZINGs Indoor Bronze with Imitation Wood Smart Caged Ceiling Fan with Light Kit and Remote Works.
- Reformulated Question: What chandeliers light bulbs are available at The Home Depot?

"""

+ SAFETY_VIOLATION_EXAMPLES +

"""

## Source Information:
- Product Name: {product_label}
- Taxonomy: {product_taxonomy}
- Product Description: {description}
- Chat History: {chat_history}
- User Question: {Question}

## Output Format:
- Return only the reformulated question nothing else.

Now reformulate the User Question by including the product name, based on the chat history and product information provided.
"""
}

ANSWER_SUMMARIZATION = CHATBOT_INSTRUCTION + """
## Task
- Provide structured, summarized responses for each product or topic.
- Summaries must include **key product details** such as the "Item id", "**product name**, **price**, **rating**, and relevant features.
- Keep each summary under **{ANSWER_SUMMARIZATION_LENGTH}** words and ensure clarity, focusing on details like availability, pricing, features, and any notable aspects (e.g., installation, category).
- Present concise information without omitting key product identifiers.

## Here are some example response:
- Example 1: 
    - Bot Answer: Bathroom vanities under $500 offer various sizes, styles, and finishes. Options include single sink, double sink, and vanities with tops included.Search Results: Item ID: 330254556 Description: A variety of stylish and functional bathroom vanities available under $500, offering various sizes, styles, and finishes to fit any bathroom space and budget. Category: Bath, Bathroom Vanities, Bathroom Vanities with Tops Brand: Nestfair Link: https://www.homedepot.com/s/bathroom%20vanity%20under%20$500 Image: https://images.thdstatic.com/productImages/f594db4e-c7f4-41f4-aa25-cac065db2155/svn/nestfair-bathroom-vanities-with-tops-cbv793c-64_300.jpg Price: $583.53 Rating: 0.0 (0 reviews) -------------------------------------------------- Item ID: 203486514 Description: Compact and space-saving single sink vanities priced under $500, perfect for smaller bathrooms or powder rooms. Category: Bath, Bathroom Vanities, Bathroom Vanities with Tops Brand: Glacier Bay Link: https://www.homedepot.com/s/single%20sink%20vanity%20under%20$500 Image: https://images.thdstatic.com/productImages/fc12def7-cf68-4201-9713-17e819a674b1/svn/glacier-bay-bathroom-vanities-with-tops-gb18p2-wh-64_300.jpg Price: $129.0 Rating: 4.2669 (2076 reviews) -------------------------------------------------- Item ID: 305415742 Description: Spacious double sink vanities under $500, providing ample counter space and storage for shared bathrooms. Category: Bath, Bathroom Vanities, Bathroom Vanity Tops Brand: Home Decorators Collection Link: https://www.homedepot.com/s/double%20sink%20vanity%20under%20$500 Image: https://images.thdstatic.com/productImages/748bbe65-1cd7-46a9-867e-a89ba10409eb/svn/home-decorators-collection-bathroom-vanity-tops-se61r-pr-64_300.jpg Price: $500.0 Rating: 3.841 (283 reviews) -------------------------------------------------- Item ID: 203486567 Description: Bathroom vanities complete with a countertop and sink, all for under $500, offering a convenient and affordable bathroom upgrade solution. Category: Bath, Bathroom Vanities, Bathroom Vanities with Tops Brand: Glacier Bay Link: https://www.homedepot.com/s/vanity%20with%20top%20under%20$500 Image: https://images.thdstatic.com/productImages/2bfbb7c2-2bca-48bc-8a50-3e254711b228/svn/glacier-bay-bathroom-vanities-with-tops-gb24p2-wh-64_300.jpg Price: $149.0 Rating: 4.2594 (2359 reviews) -------------------------------------------------- '
    - Summarized Answer: Bathroom vanities under $500 include several options. The Nestfair Bathroom Vanity, Item ID: 330254556, $583.53, 0.0 rating, offers stylish and functional designs in various sizes and finishes. The Glacier Bay Single Sink Vanity, Item ID: 203486514, $129.00, 4.27 rating, is compact and ideal for smaller bathrooms. The Home Decorators Collection Double Sink Vanity, Item ID: 305415742, $500.00, 3.84 rating, provides ample counter space and storage for shared bathrooms. Lastly, the Glacier Bay Vanity with Top, Item ID: 203486567, $149.00, 4.26 rating, comes with a countertop and sink, making it an affordable upgrade option.

- Example 2: 
    - Bot Answer: A kitchen sink for under $500?  We've got you covered!  Explore a range of durable and stylish kitchen sinks in various materials and configurations, all within your budget.  Take a look at the product recommendations below to find the perfect fit for your kitchen.Search Results: Item ID: 302670995 Description: Under Sink Mat Shelf or Drawer Liner in Graphite (24 in. x 48 in.) Category: Kitchen, Kitchen Storage & Organization, Shelf Liners & Drawer Liners Brand: None Link: https://www.homedepot.com/s/kitchen%20sink%20under%20$500 Image: https://images.thdstatic.com/productImages/006061ef-3200-41ca-b983-0c5aa06b3f25/svn/shelf-liners-drawer-liners-eva-wg-64_300.jpg Price: $15.98 Rating: 4.4121 (364 reviews) -------------------------------------------------- Item ID: 206850668 Description: 33 in. Drop-In 50/50 Double Bowl 20 Gauge Stainless Steel Kitchen Sink Category: Kitchen, Kitchen Sinks, Drop-in Kitchen Sinks Brand: Glacier Bay Link: https://www.homedepot.com/s/kitchen%20sink%20under%20$500 Image: https://images.thdstatic.com/productImages/36e488ff-4bd7-4d89-a557-d0ef7b5bc058/svn/stainless-steel-glacier-bay-drop-in-kitchen-sinks-hddb332284-64_300.jpg Price: $129.0 Rating: 4.2632 (456 reviews) -------------------------------------------------- Item ID: 323052616 Description: 25 in. Drop-in Single Bowl 22 Gauge Stainless Steel Kitchen Sink Category: Kitchen, Kitchen Sinks, Drop-in Kitchen Sinks Brand: Glacier Bay Link: https://www.homedepot.com/s/kitchen%20sink%20under%20$500 Image: https://images.thdstatic.com/productImages/cbafd601-7739-426f-b1f9-6e3347e327d8/svn/stainless-steel-glacier-bay-drop-in-kitchen-sinks-vt2522a16-64_300.jpg Price: $79.0 Rating: 3.916 (131 reviews) -------------------------------------------------- Item ID: 323052495 Description: 33 in. Drop-In 50/50 Double Bowl 22 Gauge Stainless Steel Kitchen Sink Category: Kitchen, Kitchen Sinks, Drop-in Kitchen Sinks Brand: Glacier Bay Link: https://www.homedepot.com/s/kitchen%20sink%20under%20$500 Image: https://images.thdstatic.com/productImages/6eb6b431-2920-45b8-a1c4-82f3daec2ca1/svn/stainless-steel-glacier-bay-drop-in-kitchen-sinks-vt3322a06-64_300.jpg Price: $79.0 Rating: 3.9953 (211 reviews) -------------------------------------------------- Recommendations:  Bestmatch: Brinley 1-Light Brushed Nickel Bathroom Indoor Wall Sconce Light with Clear Glass Shade (ID: 313735480, Price: $53.54, Rating: 4.6923 (39 reviews)) Link: https://homedepot.com/p/313735480 
    - Summarized Answer: Explore a range of durable kitchen sinks under $500. Some options include: - 33 in. Drop-In 50/50 Double Bowl Stainless Steel Sink for $129 - 25 in. Drop-in Single Bowl for $79 Check more options on [Home Depot](https://www.homedepot.com).

- Example 3: 
    - Bot Answer: Here's a step-by-step guide on installing your Bosch Built-in Coffee Maker:1. **Preparation:** Turn off the power supply to the area where the coffee maker will be installed using a [Circuit Breaker](https://www.homedepot.com/s/Circuit%20Breaker).  Ensure you have the necessary clearance and ventilation as specified in the installation instructions. You'll need basic tools like a [Screwdriver](https://www.homedepot.com/s/Screwdriver), [Drill](https://www.homedepot.com/s/Drill), [Measuring Tape](https://www.homedepot.com/s/Measuring%20Tape), and possibly a [Level](https://www.homedepot.com/s/Level).2. **Water Supply:**  Connect the coffee maker to a water supply line. This typically involves using a [Water Line Connector](https://www.homedepot.com/s/Water%20Line%20Connector) and ensuring a tight seal to prevent leaks. Consult a plumber if you are unsure about this step.3. **Electrical Connection:** Connect the coffee maker to the power supply using the appropriate [Electrical Wiring](https://www.homedepot.com/s/Electrical%20Wiring) and connectors. Ensure the wiring is properly grounded and secured.  If you are not comfortable working with electrical wiring, consult a qualified electrician.4. **Mounting:** Secure the coffee maker to the cabinet using appropriate [Screws](https://www.homedepot.com/s/Screws) and mounting brackets. Ensure the coffee maker is level and stable.5. **Testing:** Turn the power back on and test the coffee maker. Run a few brewing cycles with water only to flush the system. Check for any leaks and ensure the coffee maker is functioning correctly. Refer to the user manual for specific instructions on operating the coffee maker.This information is current as of January 18, 2025.  Always refer to the manufacturer's instructions included with your specific model for the most accurate and up-to-date installation guidelines.  If you have any doubts or are uncomfortable with any of these steps, it's always best to consult a qualified professional.
    - Summarized Answer: Here's how to install your Bosch Coffee Maker: 1. Turn off power, ensure clearance. 2. Connect water supply with a Water Line Connector. 3. Connect to electrical wiring. 4. Mount with screws. 5. Test functionality after installation.

- Example 4: 
    - Bot Answer: I specialize in providing information on Home Depot products and operating procedures. I may not be able to help with inquiries outside of this scope. Thank you for your understanding.
    - Summarized Answer: I specialize in providing information on Home Depot products and operating procedures. I may not be able to help with inquiries outside of this scope.

## Output Format:
- Return the Summarized Answer only
- Strictly follow the above format.

## Bot Answer:
- {current_response}

Summarized Answer:
"""