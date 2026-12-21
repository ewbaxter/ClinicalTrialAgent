import asyncio
import sys

from dotenv import load_dotenv
from anthropic import Anthropic
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from typing import List


load_dotenv()


class MCP_ChatBot:

    def __init__(self):
        # Initialize session and client objects
        self.session: ClientSession = None
        self.anthropic = Anthropic()
        self.available_tools: List[dict] = []

    async def process_query(self, query):
        messages = [{'role': 'user', 'content': query}]

        while True:
            response = self.anthropic.messages.create(max_tokens=2048,
                                                      model='claude-sonnet-5-5',
                                                      tools=self.available_tools,  # tools exposed to the LLM
                                                      messages=messages)

            # Record Claude's WHOLE reply (text and every tool_use block) as ONE assistant message
            messages.append({'role': 'assistant', 'content': response.content})

            tool_uses = [block for block in response.content if block.type == 'tool_use']

            for block in response.content:
                if block.type == 'text':
                    print(block.text)

            # No tool requests means Claude is done
            if not tool_uses:
                break

            # Answer EVERY tool_use in this reply, collecting the results into ONE user message
            tool_results = []
            for tool_use in tool_uses:
                print(f"Calling tool {tool_use.name} with args {tool_use.input}")
                result = await self.session.call_tool(tool_use.name, arguments=tool_use.input)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tool_use.id,
                    "content": [{"type": "text", "text": c.text} for c in result.content if c.type == "text"],
                    "is_error": result.isError,
                })
            messages.append({"role": "user", "content": tool_results})

    async def chat_loop(self):
        """Run an interactive chat loop"""
        print("\n Clinical Trial Chatbot Started!")
        print("Type your queries or 'quit' to exit.")

        while True:
            try:
                query = input("\nQuery: ").strip()

                if query.lower() == 'quit':
                    break

                await self.process_query(query)
                print("\n")

            except Exception as e:
                print(f"\nError: {str(e)}")

    async def connect_to_server_and_run(self):
        # Create server parameters for stdio connection
        server_params = StdioServerParameters(
            command=sys.executable,
            args=["mcp_server.py"],  # Optional command line arguments
            env=None,  # Optional environment variables
        )
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                self.session = session
                # Initialize the connection
                await session.initialize()

                # List available tools
                response = await session.list_tools()

                tools = response.tools
                print("\nConnected to server with tools:", [tool.name for tool in tools])

                self.available_tools = [{
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.inputSchema
                } for tool in response.tools]

                await self.chat_loop()


async def main():
    chatbot = MCP_ChatBot()
    await chatbot.connect_to_server_and_run()


if __name__ == "__main__":
    asyncio.run(main())
