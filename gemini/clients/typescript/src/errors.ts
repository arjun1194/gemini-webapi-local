export class GeminiApiError extends Error {
  readonly statusCode: number;
  readonly code: string;

  constructor(statusCode: number, code: string, message: string) {
    super(message);
    this.name = "GeminiApiError";
    this.statusCode = statusCode;
    this.code = code;
  }
}

export class GeminiTransportError extends Error {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "GeminiTransportError";
  }
}

export class GeminiDecodingError extends GeminiTransportError {
  constructor(message: string, options?: ErrorOptions) {
    super(message, options);
    this.name = "GeminiDecodingError";
  }
}
