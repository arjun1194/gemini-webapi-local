import { GeminiTransportError } from "./errors.js";

export interface HttpRequest {
  readonly method: "GET" | "POST" | "DELETE";
  readonly url: string;
  readonly headers: Readonly<Record<string, string>>;
  readonly body?: BodyInit;
  readonly signal?: AbortSignal;
}

export interface HttpResponse {
  readonly statusCode: number;
  readonly body: string;
}

export interface StreamResponse {
  readonly statusCode: number;
  readonly events: AsyncIterable<string>;
  readonly errorBody: string;
}

export interface HttpTransport {
  send(request: HttpRequest): Promise<HttpResponse>;
  stream(request: HttpRequest): Promise<StreamResponse>;
}

export class FetchHttpTransport implements HttpTransport {
  async send(request: HttpRequest): Promise<HttpResponse> {
    const response = await this.fetch(request);
    return { statusCode: response.status, body: await response.text() };
  }

  async stream(request: HttpRequest): Promise<StreamResponse> {
    const response = await this.fetch(request);
    if (!response.ok) {
      return {
        statusCode: response.status,
        events: emptyEvents(),
        errorBody: await response.text(),
      };
    }
    if (response.body === null) {
      throw new GeminiTransportError("Streaming response had no body");
    }
    return {
      statusCode: response.status,
      events: parseServerSentEvents(response.body),
      errorBody: "",
    };
  }

  private async fetch(request: HttpRequest): Promise<Response> {
    try {
      const init: RequestInit = {
        method: request.method,
        headers: request.headers,
      };
      if (request.body !== undefined) {
        init.body = request.body;
      }
      if (request.signal !== undefined) {
        init.signal = request.signal;
      }
      return await globalThis.fetch(request.url, init);
    } catch (error: unknown) {
      throw new GeminiTransportError("Local Gemini API request failed", {
        cause: error,
      });
    }
  }
}

async function* emptyEvents(): AsyncIterable<string> {}

async function* parseServerSentEvents(
  body: ReadableStream<Uint8Array>,
): AsyncIterable<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let dataLines: string[] = [];
  try {
    while (true) {
      const result = await reader.read();
      buffer += decoder.decode(result.value, { stream: !result.done });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (line === "") {
          if (dataLines.length > 0) {
            yield dataLines.join("\n");
            dataLines = [];
          }
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (result.done) {
        break;
      }
    }
    if (buffer.startsWith("data:")) {
      dataLines.push(buffer.slice(5).trimStart());
    }
    if (dataLines.length > 0) {
      yield dataLines.join("\n");
    }
  } finally {
    reader.releaseLock();
  }
}
