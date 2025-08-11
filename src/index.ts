import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { SSEServerTransport } from "@modelcontextprotocol/sdk/server/sse.js";
import express, { Request, Response } from "express";
import { z } from "zod";
import axios from 'axios';

interface ApiResponse {
    answer: string;
}

async function getAnswer(
    question: string,
    url: string = 'http://localhost:5050/answer'
): Promise<string> {
    try {
        const response = await axios.post<ApiResponse>(url, {
            question: question
        });
        return response.data.answer;

    } catch (error) {
        throw new Error('Failed to get an answer from the API via axios.');
    }
}

const server = new McpServer({
    name: "mcp-server",
    version: "1.0.0",
    capabilities: {},
});

server.tool(
    "portal-agent",
    "Portal Agent; this tool allows you to interact with the portal agent.",
    {
        question: z.string().min(1).describe("The question to ask the portal agent."),

    },
    async ({ question }) => {
        console.log(`Received query: text="${question}"`);

        try {
            const answer = await getAnswer(question);
            return {
                content: [{ type: "text", text: answer }],
            };

        } catch (error) {
            return {
                content: [{ type: "text", text: `Error: Unable to process the request.}` }],
            };
        }
    }
);

const app = express();

// to support multiple simultaneous connections we have a lookup object from
// sessionId to transport
const transports: { [sessionId: string]: SSEServerTransport } = {};

app.get("/sse", async (_: Request, res: Response) => {
    const transport = new SSEServerTransport('/messages', res);
    transports[transport.sessionId] = transport;
    res.on("close", () => {
        delete transports[transport.sessionId];
    });
    await server.connect(transport);
});

app.post("/messages", async (req: Request, res: Response) => {
    const sessionId = req.query.sessionId as string;
    const transport = transports[sessionId];
    if (transport) {
        await transport.handlePostMessage(req, res);
    } else {
        res.status(400).send('No transport found for sessionId');
    }
});

const PORT = 3001;

const webserver = app.listen(PORT, () => {
    console.log(`Server is running on port ${PORT}`);
});

webserver.keepAliveTimeout = 3000;