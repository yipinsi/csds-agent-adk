import unittest
from unittest.mock import MagicMock, AsyncMock, patch
from google.adk.agents import LlmAgent
from google.genai import types
from google.adk.tools import ToolContext, AgentTool

from com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent import (
    create_router_agent,
    SharedSessionAgentTool,
    skip_summarization_before_model_callback
)

class TestRouterAgent(unittest.IsolatedAsyncioTestCase):

    @patch("com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent.ConfigurationManagerUtils")
    @patch("com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent.create_product_agent")
    @patch("com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent.create_paint_agent")
    def test_create_router_agent(self, mock_create_paint, mock_create_product, mock_config):
        # Setup mocks
        mock_config.config_data = {
            'services': {
                'magic-paint-agent': {'enabled': True}
            }
        }
        
        mock_product_agent = MagicMock(spec=LlmAgent)
        mock_product_agent.name = "product_agent"
        mock_create_product.return_value = mock_product_agent

        mock_paint_agent = MagicMock(spec=LlmAgent)
        mock_paint_agent.name = "paint_agent"
        mock_create_paint.return_value = mock_paint_agent

        mock_session_service = MagicMock()

        # Execute
        agent = create_router_agent("flash025", session_service=mock_session_service)

        # Assert
        self.assertIsInstance(agent, LlmAgent)
        self.assertEqual(agent.name, "router_agent")
        
        # Verify tools are added
        # Note: We can't easily check the list of tools directly if they are wrapped, 
        # but we can verify the creation functions were called.
        mock_create_product.assert_called_once()
        mock_create_paint.assert_called_once()

    async def test_shared_session_agent_tool_reuses_session(self):
        # Setup
        mock_agent = MagicMock(spec=LlmAgent)
        mock_agent.name = "sub_agent"
        mock_agent.input_schema = None
        mock_agent.output_schema = None

        mock_session_service = AsyncMock()
        mock_session = MagicMock()
        mock_session.id = "parent_session_123"
        mock_session.events = []
        mock_session_service.get_session.return_value = mock_session

        tool = SharedSessionAgentTool(agent=mock_agent, session_service=mock_session_service)

        # Mock ToolContext
        mock_context = MagicMock(spec=ToolContext)
        mock_context._invocation_context = MagicMock()
        mock_context._invocation_context.user_id = "user_123"
        mock_context._invocation_context.credential_service = MagicMock()
        mock_context._invocation_context.plugin_manager = MagicMock()
        mock_context._invocation_context.plugin_manager.plugins = []
        
        # KEY: Parent session ID is in the state
        mock_context.state = {"_parent_session_id": "parent_session_123"}
        
        args = {"request": "hello"}

        # We mock the Runner to avoid actual execution
        with patch("com.homedepot.magic_apron_assistant.agents.router_agent.RouterAgent.Runner") as MockRunner:
            mock_runner_instance = MockRunner.return_value
            # Async iterator for run_async
            async def async_iter(*args, **kwargs):
                yield MagicMock(content=types.Content(parts=[types.Part(text="response")]), actions=None)
            
            mock_runner_instance.run_async = MagicMock(side_effect=async_iter)

            # Execute
            result = await tool.run_async(args=args, tool_context=mock_context)

            # Assert
            self.assertEqual(result, "response")
            
            # Verify get_session was called with the parent session ID
            mock_session_service.get_session.assert_called_with(
                app_name="sub_agent",
                user_id="user_123",
                session_id="parent_session_123" # Must reuse!
            )

    def test_skip_summarization_callback(self):
        # Setup LlmRequest with a function response
        mock_content = MagicMock()
        mock_content.parts = [
            MagicMock(function_response=MagicMock(response={"result": "tool_output"}))
        ]
        
        mock_request = MagicMock()
        mock_request.contents = [mock_content]
        
        # Execute
        response = skip_summarization_before_model_callback(MagicMock(), mock_request)
        
        # Assert
        self.assertIsNotNone(response)
        self.assertEqual(response.content.parts[0].text, "tool_output")

if __name__ == "__main__":
    unittest.main()
