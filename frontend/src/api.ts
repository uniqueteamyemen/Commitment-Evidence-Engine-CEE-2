// The session token is held in memory only (not localStorage/sessionStorage).
let authToken: string | null = null;
let unauthorizedHandler: (() => void) | null = null;
let installed = false;

export function setAuthToken(token: string | null): void {
  authToken = token;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

/**
 * Install one fetch wrapper that attaches the in-memory Bearer token and
 * reports expired/revoked sessions through the registered handler.
 */
export function installAuthFetch(): void {
  if (installed) return;
  installed = true;
  const originalFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const headers = new Headers(init?.headers);
    if (authToken) {
      headers.set("Authorization", `Bearer ${authToken}`);
    }
    const response = await originalFetch(input, { ...init, headers });
    if (response.status === 401) {
      const handler = unauthorizedHandler;
      if (handler) handler();
    }
    return response;
  };
}
