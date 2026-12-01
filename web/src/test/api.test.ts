import { describe, it, expect, vi, beforeEach } from "vitest";

// Mock fetch globally
const mockFetch = vi.fn();
vi.stubGlobal("fetch", mockFetch);

// Import after mocking
const { api } = await import("@/lib/api");

beforeEach(() => {
  mockFetch.mockReset();
});

describe("api", () => {
  describe("health", () => {
    it("calls GET /api/health", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ status: "ok" }),
      });
      const result = await api.health();
      expect(result).toEqual({ status: "ok" });
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/health",
        expect.objectContaining({ headers: expect.any(Object) }),
      );
    });
  });

  describe("listClaims", () => {
    it("passes query params", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ claims: [], count: 0 }),
      });
      await api.listClaims({ entity_key: "person:alice", limit: 5 });
      const url = mockFetch.mock.calls[0][0] as string;
      expect(url).toContain("entity_key=person%3Aalice");
      expect(url).toContain("limit=5");
    });
  });

  describe("getLLMSettings", () => {
    it("calls GET /api/settings/llm", async () => {
      const settings = { default_provider: "ollama", providers: {} };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(settings),
      });
      const result = await api.getLLMSettings();
      expect(result).toEqual(settings);
    });
  });

  describe("updateLLMSettings", () => {
    it("calls PUT with body", async () => {
      const body = { default_provider: "deepseek", providers: {} };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(body),
      });
      await api.updateLLMSettings(body);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/settings/llm",
        expect.objectContaining({
          method: "PUT",
          body: JSON.stringify(body),
        }),
      );
    });
  });

  describe("graphNeighbors", () => {
    it("calls GET with claim_id param", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ relations: [], claim_id: "c1" }),
      });
      await api.graphNeighbors("c1", { depth: 2 });
      const url = mockFetch.mock.calls[0][0] as string;
      expect(url).toContain("claim_id=c1");
      expect(url).toContain("depth=2");
    });
  });

  describe("sendMessage", () => {
    it("sends message to conversation", async () => {
      const response = {
        success: true,
        message: { id: "msg-1", content: "hello", role: "user", created_at: "2026-01-01T00:00:00Z" },
      };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(response),
      });
      const result = await api.sendMessage("conv-1", "hello");
      expect(result).toEqual(response);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/conversations/conv-1/messages",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ content: "hello" }),
        }),
      );
    });

    it("includes files when provided", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ success: true }),
      });
      await api.sendMessage("conv-1", "see attachment", ["file-a.txt"]);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/conversations/conv-1/messages",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ content: "see attachment", files: ["file-a.txt"] }),
        }),
      );
    });

    it("omits files key when array is empty", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ success: true }),
      });
      await api.sendMessage("conv-1", "no files", []);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/conversations/conv-1/messages",
        expect.objectContaining({
          body: JSON.stringify({ content: "no files" }),
        }),
      );
    });
  });

  describe("uploadFile", () => {
    it("uploads file with correct content type", async () => {
      const uploadResponse = { success: true, file_id: "f-123", filename: "test.txt" };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(uploadResponse),
      });

      const file = new File(["test content"], "test.txt", { type: "text/plain" });
      const result = await api.uploadFile(file);

      expect(result).toEqual(uploadResponse);
      const [, options] = mockFetch.mock.calls[0];
      expect(options.method).toBe("POST");
      expect(options.body).toBeInstanceOf(FormData);
      // Content-Type must NOT be set manually; browser sets multipart boundary
      expect(options.headers).toBeUndefined();
    });
  });

  describe("batchUpdateClaimState", () => {
    it("updates claim states in batch", async () => {
      const response = {
        success: true,
        updated_count: 3,
        requested_count: 3,
        new_state: "verified",
      };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(response),
      });
      const result = await api.batchUpdateClaimState(["c1", "c2", "c3"], "verified");
      expect(result).toEqual(response);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/claims/batch-update-state",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ claim_ids: ["c1", "c2", "c3"], state: "verified" }),
        }),
      );
    });
  });

  describe("batchDeleteClaims", () => {
    it("deletes claims in batch", async () => {
      const response = {
        success: true,
        deleted_count: 2,
        requested_count: 2,
      };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(response),
      });
      const result = await api.batchDeleteClaims(["c1", "c2"]);
      expect(result).toEqual(response);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/claims/batch-delete",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ claim_ids: ["c1", "c2"] }),
        }),
      );
    });
  });

  describe("memoryPromote", () => {
    it("promotes memory level", async () => {
      const response = {
        success: true,
        message: "Claim promoted",
      };
      mockFetch.mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve(response),
      });
      const result = await api.memoryPromote({ claim_id: "c42", to_level: "L3" });
      expect(result).toEqual(response);
      expect(mockFetch).toHaveBeenCalledWith(
        "/api/memory/promote",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ claim_id: "c42", to_level: "L3" }),
        }),
      );
    });
  });

  describe("error handling", () => {
    it("throws ApiError on non-ok response", async () => {
      mockFetch.mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: () => Promise.resolve({ error: "Internal error" }),
        statusText: "Internal Server Error",
      });
      await expect(api.health()).rejects.toThrow("Internal error");
    });
  });
});
