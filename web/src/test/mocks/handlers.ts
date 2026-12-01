import { http, HttpResponse } from "msw";

// ---------------------------------------------------------------------------
// In-memory test store -- simulates backend state across handler calls
// ---------------------------------------------------------------------------

export interface TestEvidence {
  id: string;
  content: string;
  type: string;
  source: string;
  captured_at: string;
  ingested_at: string;
  is_deleted: boolean;
  metadata: Record<string, unknown>;
}

export interface TestClaim {
  id: string;
  claim_type: string;
  entity_key: string;
  content: string;
  confidence: number;
  evidence_ids: string[];
  state: string;
  memory_level: string;
  access_count: number;
  last_accessed_at: string | null;
  expires_at: string | null;
  promoted_from: string | null;
  created_at: string;
  superseded_by: string | null;
  metadata: Record<string, unknown>;
}

export interface TestPerson {
  person_id: string;
  display_name: string;
  aliases: string[];
  claim_count: number;
  evidence_count: number;
}

export const store = {
  evidence: [] as TestEvidence[],
  claims: [] as TestClaim[],
  persons: [] as TestPerson[],
};

// ---------------------------------------------------------------------------
// Seed data -- pre-populated for the golden path
// ---------------------------------------------------------------------------

export function seedTestData() {
  store.evidence = [
    {
      id: "ev-001",
      content: "Alice joined Acme Corp as a software engineer in January 2024.",
      type: "text",
      source: "manual",
      captured_at: "2024-01-15T10:00:00Z",
      ingested_at: "2024-01-15T10:00:00Z",
      is_deleted: false,
      metadata: {},
    },
    {
      id: "ev-002",
      content: "Alice was promoted to senior engineer in June 2024.",
      type: "text",
      source: "manual",
      captured_at: "2024-06-20T14:30:00Z",
      ingested_at: "2024-06-20T14:30:00Z",
      is_deleted: false,
      metadata: {},
    },
  ];

  store.claims = [
    {
      id: "cl-001",
      claim_type: "fact",
      entity_key: "person:alice",
      content: "Alice is a software engineer at Acme Corp.",
      confidence: 0.9,
      evidence_ids: ["ev-001"],
      state: "active",
      memory_level: "core",
      access_count: 5,
      last_accessed_at: "2024-06-01T00:00:00Z",
      expires_at: null,
      promoted_from: null,
      created_at: "2024-01-16T00:00:00Z",
      superseded_by: null,
      metadata: {},
    },
    {
      id: "cl-002",
      claim_type: "fact",
      entity_key: "person:alice",
      content: "Alice was promoted to senior engineer at Acme Corp in June 2024.",
      confidence: 0.85,
      evidence_ids: ["ev-001", "ev-002"],
      state: "active",
      memory_level: "working",
      access_count: 2,
      last_accessed_at: null,
      expires_at: null,
      promoted_from: null,
      created_at: "2024-06-21T00:00:00Z",
      superseded_by: null,
      metadata: {},
    },
  ];

  store.persons = [
    {
      person_id: "person:alice",
      display_name: "Alice",
      aliases: ["Alice Smith"],
      claim_count: 2,
      evidence_count: 2,
    },
  ];
}

// ---------------------------------------------------------------------------
// Handlers -- MSW v2 path-only patterns (no host prefix)
// ---------------------------------------------------------------------------

export const handlers = [
  // ── Health (called by Layout sidebar) ──
  http.get("/api/health", () => {
    return HttpResponse.json({
      status: "ok",
      version: "0.1.0",
      database: true,
    });
  }),

  // ── DB Status ──
  http.get("/api/db/status", () => {
    return HttpResponse.json({
      success: true,
      database: true,
      evidence_count: store.evidence.filter((e) => !e.is_deleted).length,
      claim_count: store.claims.length,
      relation_count: 0,
      person_count: store.persons.length,
      coverage_pct: 60,
      table_sizes: {},
      last_extraction: "2024-06-21T00:00:00Z",
      recent_errors_24h: 0,
      db_file_size_bytes: 102400,
      counts: {
        evidence: store.evidence.filter((e) => !e.is_deleted).length,
        claim: store.claims.length,
        person: store.persons.length,
      },
    });
  }),

  // ── DB Dashboard ──
  http.get("/api/db/dashboard", () => {
    return HttpResponse.json({
      success: true,
      quality: {
        total_claims: store.claims.length,
        avg_confidence: 0.875,
        claim_type_distribution: { fact: 2 },
        confidence_distribution: { high: 1, medium: 1, low: 0 },
      },
      activity: {
        last_extraction: "2024-06-21T00:00:00Z",
        last_evidence: "2024-06-20T14:30:00Z",
        last_dream: null,
        recent_errors_24h: 0,
        total_evidence: store.evidence.filter((e) => !e.is_deleted).length,
      },
    });
  }),

  // ── LLM Health ──
  http.get("/api/settings/llm/health", () => {
    return HttpResponse.json({
      configured: true,
      provider: "openai",
      model: "gpt-4o-mini",
      base_url: "https://api.openai.com/v1",
      message: "Provider configured and healthy",
    });
  }),

  // ── LLM Settings GET ──
  http.get("/api/settings/llm", () => {
    return HttpResponse.json({
      default_provider: "openai",
      providers: {
        openai: {
          base_url: "https://api.openai.com/v1",
          model: "gpt-4o-mini",
          api_key: "",
          temperature: 0.7,
        },
      },
    });
  }),

  // ── LLM Settings PUT ──
  http.put("/api/settings/llm", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(body);
  }),

  // ── Claim Stats ──
  http.get("/api/claims/stats", () => {
    const byState: Record<string, number> = {};
    const byType: Record<string, number> = {};
    const byMemoryLevel: Record<string, number> = {};
    for (const c of store.claims) {
      byState[c.state] = (byState[c.state] || 0) + 1;
      byType[c.claim_type] = (byType[c.claim_type] || 0) + 1;
      byMemoryLevel[c.memory_level] = (byMemoryLevel[c.memory_level] || 0) + 1;
    }
    return HttpResponse.json({
      success: true,
      total: store.claims.length,
      by_state: byState,
      by_namespace: {},
      by_claim_type: byType,
      top_entity_keys: store.persons.map((p) => ({
        entity_key: p.person_id,
        count: p.claim_count,
      })),
      confidence_distribution: { high: 1, medium: 1, low: 0 },
      by_memory_level: byMemoryLevel,
    });
  }),

  // ── Claims list ──
  http.get("/api/claims", ({ request }) => {
    const url = new URL(request.url);
    const state = url.searchParams.get("state");
    let filtered = [...store.claims];
    if (state) filtered = filtered.filter((c) => c.state === state);
    return HttpResponse.json({
      success: true,
      count: filtered.length,
      total_count: store.claims.length,
      has_more: false,
      offset: 0,
      claims: filtered,
    });
  }),

  // ── Claims search ──
  http.get("/api/claims/search", ({ request }) => {
    const url = new URL(request.url);
    const q = url.searchParams.get("q") ?? "";
    const filtered = store.claims.filter(
      (c) =>
        c.content.toLowerCase().includes(q.toLowerCase()) ||
        c.entity_key.toLowerCase().includes(q.toLowerCase()),
    );
    return HttpResponse.json({
      success: true,
      count: filtered.length,
      total_count: filtered.length,
      has_more: false,
      offset: 0,
      claims: filtered,
    });
  }),

  // ── Claim detail ──
  http.get("/api/claims/:id", ({ params }) => {
    const claim = store.claims.find((c) => c.id === params.id);
    if (!claim) {
      return HttpResponse.json(
        { success: false, error: "Claim not found" },
        { status: 404 },
      );
    }
    return HttpResponse.json({ success: true, claim });
  }),

  // ── Update claim state ──
  http.patch("/api/claims/:id/state", async ({ params, request }) => {
    const body = (await request.json()) as { state: string };
    const claim = store.claims.find((c) => c.id === params.id);
    if (!claim) {
      return HttpResponse.json(
        { success: false, error: "Claim not found" },
        { status: 404 },
      );
    }
    claim.state = body.state;
    return HttpResponse.json({
      success: true,
      claim_id: params.id,
      new_state: body.state,
    });
  }),

  // ── Evidence search ──
  http.get("/api/evidence/search", ({ request }) => {
    const url = new URL(request.url);
    const query = url.searchParams.get("query") ?? "";
    const filtered = store.evidence.filter(
      (e) =>
        !e.is_deleted &&
        (query === "" || e.content.toLowerCase().includes(query.toLowerCase())),
    );
    return HttpResponse.json({
      success: true,
      count: filtered.length,
      has_more: false,
      offset: 0,
      evidence: filtered,
    });
  }),

  // ── Evidence list ──
  http.get("/api/evidence/list", () => {
    const active = store.evidence.filter((e) => !e.is_deleted);
    return HttpResponse.json({
      success: true,
      total: active.length,
      count: active.length,
      offset: 0,
      has_more: false,
      evidence: active,
    });
  }),

  // ── Add evidence text ──
  http.post("/api/evidence/text", async ({ request }) => {
    const body = (await request.json()) as {
      text: string;
      source_type?: string;
    };
    const newEvidence: TestEvidence = {
      id: `ev-${String(store.evidence.length + 1).padStart(3, "0")}`,
      content: body.text,
      type: body.source_type ?? "text",
      source: body.source_type ?? "manual",
      captured_at: new Date().toISOString(),
      ingested_at: new Date().toISOString(),
      is_deleted: false,
      metadata: {},
    };
    store.evidence.push(newEvidence);
    return HttpResponse.json({ success: true });
  }),

  // ── Identity persons ──
  http.get("/api/identity/persons", () => {
    return HttpResponse.json({
      success: true,
      persons: store.persons,
    });
  }),

  // ── Person card ──
  http.get("/api/persons/:name/card", ({ params }) => {
    const name = String(params.name);
    const person = store.persons.find(
      (p) =>
        p.person_id === name ||
        p.display_name.toLowerCase() === name.toLowerCase() ||
        p.aliases.some((a) => a.toLowerCase() === name.toLowerCase()),
    );
    if (!person) {
      return HttpResponse.json(
        { success: false, error: "Person not found" },
        { status: 404 },
      );
    }
    const personClaims = store.claims.filter(
      (c) => c.entity_key === person.person_id,
    );
    const personEvidence = store.evidence.filter(
      (e) =>
        !e.is_deleted &&
        personClaims.some((c) => c.evidence_ids.includes(e.id)),
    );
    return HttpResponse.json({
      success: true,
      person_key: person.person_id,
      display_name: person.display_name,
      aliases: person.aliases,
      claim_count: personClaims.length,
      evidence_count: personEvidence.length,
      claims: personClaims,
      evidences: personEvidence,
      timeline: [],
      timeline_bucket_count: 0,
      category_suggestions: [],
    });
  }),

  // ── Extract (non-streaming) ──
  http.post("/api/extract", async () => {
    return HttpResponse.json({
      success: true,
      evidence_processed: 2,
      claims_extracted: 1,
      claims_merged: 0,
      claims_blocked: 0,
      claims_flagged: 0,
      llm_failures: 0,
      persons_processed: 1,
      duration_seconds: 3.2,
    });
  }),

  // ── Dream settings ──
  http.get("/api/settings/dream", () => {
    return HttpResponse.json({
      trigger_mode: "manual",
      idle_minutes: 30,
      cron: "0 3 * * *",
      halflife_days: 30,
    });
  }),

  http.put("/api/settings/dream", async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json(body);
  }),

  // ── Graph stats ──
  http.get("/api/graph/stats", () => {
    return HttpResponse.json({
      success: true,
      total_claims: store.claims.length,
      total_relations: 0,
      by_type: {},
      avg_confidence: 0.875,
      top_connected: [],
      orphan_claims: 0,
    });
  }),

  // ── Logs ──
  http.get("/api/logs", () => {
    return HttpResponse.json({
      lines: [
        "2024-06-21 INFO Application started",
        "2024-06-21 INFO Extraction complete",
      ],
      total: 2,
      path: "/tmp/test.log",
    });
  }),

  http.get("/api/logs/list", () => {
    return HttpResponse.json({
      success: true,
      files: [
        {
          name: "app.log",
          path: "/tmp/app.log",
          size_bytes: 1024,
          modified_at: "2024-06-21T00:00:00Z",
        },
      ],
      log_dir: "/tmp",
    });
  }),

  // ── Settings data dir ──
  http.get("/api/settings/data-dir", () => {
    return HttpResponse.json({
      success: true,
      data_dir: "/tmp/openeternal",
      uploads_dir: "/tmp/openeternal/uploads",
      exports_dir: "/tmp/openeternal/exports",
      db_dir: "/tmp/openeternal/db",
      uploads_exists: true,
      exports_exists: false,
    });
  }),

  // ── Claim entities ──
  http.get("/api/claims/entities", () => {
    const entities: Record<string, number> = {};
    for (const c of store.claims) {
      entities[c.entity_key] = (entities[c.entity_key] || 0) + 1;
    }
    return HttpResponse.json({
      success: true,
      entities: Object.entries(entities).map(([entity_key, claim_count]) => ({
        entity_key,
        claim_count,
      })),
      count: Object.keys(entities).length,
    });
  }),

  // ── Claim audit ──
  http.get("/api/claims/audit", () => {
    return HttpResponse.json({
      success: true,
      orphan_claims: [],
      orphan_count: 0,
      flagged_summary: {},
    });
  }),

  // ── Claim review flags ──
  http.post("/api/claims/review-flags", async () => {
    return HttpResponse.json({
      success: true,
      summary: {},
      cleanup: { superseded: 0, dismissed: 0 },
      dismiss: { reason: "", matched: 0, updated: 0 },
    });
  }),

  // ── Batch update claim state ──
  http.post("/api/claims/batch-update-state", async ({ request }) => {
    const body = (await request.json()) as {
      claim_ids: string[];
      state: string;
    };
    for (const id of body.claim_ids) {
      const claim = store.claims.find((c) => c.id === id);
      if (claim) claim.state = body.state;
    }
    return HttpResponse.json({
      success: true,
      updated_count: body.claim_ids.length,
      requested_count: body.claim_ids.length,
      new_state: body.state,
    });
  }),

  // ── Settings TOML ──
  http.get("/api/settings/toml", () => {
    return HttpResponse.json({
      content: "[llm]\ndefault_provider = 'openai'\n",
      path: "/tmp/config.toml",
    });
  }),

  http.put("/api/settings/toml", async () => {
    return HttpResponse.json({ success: true });
  }),
];
