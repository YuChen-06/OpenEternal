import { useState, useCallback, useMemo } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useT } from "../lib/i18n";
import Spinner from "../components/Spinner";
import EmptyState from "../components/EmptyState";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Search, Users, FileText, BrainCircuit, ArrowRight } from "lucide-react";

type TabId = "all" | "people" | "claims" | "evidence";

export default function QueryPage() {
  const t = useT();
  const [searchParams, setSearchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") ?? "");
  const [activeTab, setActiveTab] = useState<TabId>(
    (searchParams.get("tab") as TabId) ?? "all"
  );
  const [committedQuery, setCommittedQuery] = useState(searchParams.get("q") ?? "");

  const handleSearch = useCallback(() => {
    if (!query.trim()) return;
    setCommittedQuery(query);
    setSearchParams({ q: query, tab: activeTab });
  }, [query, activeTab, setSearchParams]);

  const handleTabChange = useCallback(
    (tab: TabId) => {
      setActiveTab(tab);
      if (committedQuery) {
        setSearchParams({ q: committedQuery, tab });
      }
    },
    [committedQuery, setSearchParams]
  );

  // Parallel queries for all three domains
  // Note: persons query does NOT include committedQuery in key because the API has no query param
  const { data: personsData, isLoading: personsLoading } = useQuery({
    queryKey: ["identity", "persons"],
    queryFn: () => api.listPersons(),
    enabled: !!committedQuery && (activeTab === "all" || activeTab === "people"),
    staleTime: 300_000, // 5 minutes - persons list doesn't change often
  });

  const { data: claimsData, isLoading: claimsLoading } = useQuery({
    queryKey: ["claims", "search", committedQuery],
    queryFn: () => api.searchClaims(committedQuery, { limit: 20 }),
    enabled: !!committedQuery,
    staleTime: 30_000,
  });

  const { data: evidenceData, isLoading: evidenceLoading } = useQuery({
    queryKey: ["evidence", "search", committedQuery],
    queryFn: () => api.searchEvidence(committedQuery, { limit: 20 }),
    enabled: !!committedQuery,
    staleTime: 30_000,
  });

  // Memoized client-side person filtering
  const filteredPersons = useMemo(() => {
    if (!personsData?.persons || !committedQuery) return [];
    const q = committedQuery.toLowerCase();
    return personsData.persons.filter((p) =>
      p.display_name?.toLowerCase().includes(q) ||
      p.aliases?.some((a: string) => a.toLowerCase().includes(q))
    );
  }, [personsData?.persons, committedQuery]);

  const isLoading = personsLoading || claimsLoading || evidenceLoading;
  const hasResults =
    filteredPersons.length > 0 ||
    (claimsData?.claims?.length ?? 0) > 0 ||
    (evidenceData?.results?.length ?? 0) > 0;

  // Memoized tab counts
  const tabs = useMemo(() => [
    { id: "all" as TabId, label: t("query.tab.all"), icon: Search, count: filteredPersons.length + (claimsData?.claims?.length ?? 0) + (evidenceData?.results?.length ?? 0) },
    { id: "people" as TabId, label: t("query.tab.people"), icon: Users, count: filteredPersons.length },
    { id: "claims" as TabId, label: t("query.tab.claims"), icon: BrainCircuit, count: claimsData?.claims?.length ?? 0 },
    { id: "evidence" as TabId, label: t("query.tab.evidence"), icon: FileText, count: evidenceData?.results?.length ?? 0 },
  ], [filteredPersons.length, claimsData?.claims?.length, evidenceData?.results?.length, t]);

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">{t("query.title")}</h2>
        <p className="text-sm text-muted-foreground">{t("query.desc")}</p>
      </div>

      {/* Search input */}
      <div className="flex gap-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          placeholder={t("query.placeholder")}
          className="flex-1"
          aria-label={t("query.placeholder")}
        />
        <Button onClick={handleSearch} disabled={!query.trim()}>
          <Search className="mr-1.5 h-4 w-4" />
          {t("query.search")}
        </Button>
      </div>

      {/* Tabs */}
      {committedQuery && (
        <div className="grid grid-cols-2 gap-1 border-b border-border sm:flex">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              onClick={() => handleTabChange(tab.id)}
              className={`flex min-w-0 min-h-[44px] items-center justify-center gap-1.5 px-3 py-2 text-sm font-medium border-b-2 transition-colors sm:min-h-0 sm:justify-start ${
                activeTab === tab.id
                  ? "border-primary text-primary"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              <tab.icon className="h-4 w-4" />
              {tab.label}
              {committedQuery && (
                <span className="ml-1 text-xs text-muted-foreground">({tab.count})</span>
              )}
            </button>
          ))}
        </div>
      )}

      {/* Loading */}
      {isLoading && <Spinner />}

      {/* Empty state */}
      {!committedQuery && (
        <EmptyState
          icon={Search}
          title={t("query.empty.query")}
          description={t("query.empty.hint")}
        />
      )}

      {committedQuery && !isLoading && !hasResults && (
        <EmptyState
          icon={Search}
          title={t("query.empty.noResults")}
          description={t("query.empty.tryDifferent")}
        />
      )}

      {/* Results */}
      {committedQuery && !isLoading && hasResults && (
        <div className="space-y-6">
          {/* People */}
          {(activeTab === "all" || activeTab === "people") && filteredPersons.length > 0 && (
            <section>
              <h3 className="mb-3 flex items-center gap-2 text-sm font-medium text-foreground">
                <Users className="h-4 w-4" />
                {t("query.section.people")} ({filteredPersons.length})
              </h3>
              <div className="space-y-2">
                {filteredPersons.map((person) => (
                  <Link
                    key={person.person_id}
                    to={`/person/${encodeURIComponent(person.display_name)}`}
                    className="flex items-center justify-between rounded-lg border border-border bg-card p-3 transition-colors hover:border-primary/40 hover:shadow-sm"
                  >
                    <div>
                      <p className="text-sm font-medium text-foreground">{person.display_name}</p>
                      {person.aliases && person.aliases.length > 0 && (
                        <p className="text-xs text-muted-foreground">
                          {person.aliases.join(", ")}
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-3 text-xs text-muted-foreground">
                      <span>{person.claim_count ?? 0} claims</span>
                      <span>{person.evidence_count ?? 0} evidence</span>
                      <ArrowRight className="h-4 w-4" />
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          )}

          {/* Claims */}
          {(activeTab === "all" || activeTab === "claims") && (claimsData?.claims?.length ?? 0) > 0 && (
            <section>
              <h3 className="mb-3 flex items-center gap-2 text-sm font-medium text-foreground">
                <BrainCircuit className="h-4 w-4" />
                {t("query.section.claims")} ({claimsData?.claims?.length})
              </h3>
              <div className="space-y-2">
                {claimsData?.claims?.map((claim) => (
                  <div
                    key={claim.id}
                    className="rounded-lg border border-border bg-card p-3"
                  >
                    <div className="flex items-center gap-2 mb-1">
                      <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium">
                        {claim.claim_type}
                      </span>
                      <span className="text-xs text-muted-foreground">{claim.entity_key}</span>
                      <span className="ml-auto text-xs text-muted-foreground">
                        {Math.round(claim.confidence * 100)}%
                      </span>
                    </div>
                    <p className="text-sm text-foreground">{claim.content}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Evidence */}
          {(activeTab === "all" || activeTab === "evidence") && (evidenceData?.results?.length ?? 0) > 0 && (
            <section>
              <h3 className="mb-3 flex items-center gap-2 text-sm font-medium text-foreground">
                <FileText className="h-4 w-4" />
                {t("query.section.evidence")} ({evidenceData?.results?.length})
              </h3>
              <div className="space-y-2">
                {evidenceData?.results?.map((ev) => (
                  <Link
                    key={ev.id}
                    to={`/evidence?q=${encodeURIComponent(ev.id)}`}
                    className="block rounded-lg border border-border bg-card p-3 transition-colors hover:border-primary/40 hover:shadow-sm"
                  >
                    <div className="flex items-center gap-2 mb-1">
                      <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium">
                        {ev.type}
                      </span>
                      <span className="text-xs text-muted-foreground">{ev.source}</span>
                      <ArrowRight className="ml-auto h-4 w-4 text-muted-foreground" />
                    </div>
                    <p className="text-sm text-foreground line-clamp-2">{ev.content}</p>
                  </Link>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
