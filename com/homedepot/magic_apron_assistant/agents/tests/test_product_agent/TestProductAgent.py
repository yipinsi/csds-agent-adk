import unittest
from unittest.mock import MagicMock, AsyncMock, patch
from google.genai import types
from google.adk.agents.callback_context import CallbackContext

from com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent import (
    create_product_agent,
    product_agent_before_agent_callback,
    ProductAgentState
)

class TestProductAgentADK(unittest.IsolatedAsyncioTestCase):

    def test_create_product_agent(self):
        agent = create_product_agent("flash025")
        self.assertEqual(agent.name, "product_agent")
        # Ensure tools are loaded
        self.assertTrue(len(agent.tools) > 0)

    @patch("com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent.RehubConfigOrchestrator")
    @patch("com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent.RecommendationDataProcessor")
    @patch("com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent.AsyncUtilsTasks")
    async def test_before_agent_callback_updates_state(self, mock_tasks, mock_processor, mock_rehub):
        # Setup
        mock_context = MagicMock(spec=CallbackContext)
        mock_context.agent_name = "product_agent"
        # Initial state with request_json
        request_json = '{"userContext": {"storeId": "999", "zipCode": "12345"}, "questionContext": {"itemId": "555"}}'
        mock_context.state = {"request_json": request_json}
        
        # User question
        mock_context.user_content = types.Content(parts=[types.Part(text="tell me about this product")])

        # Mocks
        mock_rehub.is_feature_switch_enabled.return_value = False # Disable ISQ deals for this test
        
        # Mock taxonomy return
        mock_tasks.run_async_task.return_value = ("Tools > Power Tools", "A great drill", "Drill X")

        # Execute
        result = await product_agent_before_agent_callback(mock_context)

        # Assert
        self.assertIsNone(result) # Should continue to agent execution
        
        # Check state updates
        self.assertEqual(mock_context.state["store_id"], "999")
        self.assertEqual(mock_context.state["store_zip"], "12345")
        self.assertEqual(mock_context.state["item_id"], "555")
        self.assertEqual(mock_context.state["product_taxonomy"], "Tools > Power Tools")

    @patch("com.homedepot.magic_apron_assistant.agents.product_agent.ProductAgent.RehubConfigOrchestrator")
    async def test_before_agent_callback_isq_deals(self, mock_rehub):
        # Setup for ISQ Deals
        mock_context = MagicMock(spec=CallbackContext)
        mock_context.state = {"request_json": '{}'} # Minimal valid json
        mock_context.user_content = types.Content(parts=[types.Part(text="What is on sale right now?")])

        mock_rehub.is_feature_switch_enabled.return_value = True
        mock_rehub.get_value_from_config_service.side_effect = [
            "What is on sale right now?", # Question
            "Big sale today!" # Response
        ]

        # Execute
        result = await product_agent_before_agent_callback(mock_context)

        # Assert
        self.assertIsNotNone(result)
        self.assertEqual(result.parts[0].text, "Big sale today!")
        self.assertEqual(mock_context.state["intent"], "Deals")

if __name__ == "__main__":
    unittest.main()
