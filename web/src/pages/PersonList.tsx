import { useState, useMemo } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useT } from "../lib/i18n";
import Spinner from "../components/Spinner";
import ErrorBanner from "../components/ErrorBanner";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Users, Search, ArrowUpDown } from "lucide-react";

type SortKey = "display_name" | "claim_count" | "evidence_count";
type SortDir = "asc" | "desc";

export default function PersonList() {
  const t = useT();
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("display_name");
  const [sortDir, setSortDir] = useState<SortDir>("asc");

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ["listPersons"],
    queryFn: () => api.listPersons(),
  });

  const persons = data?.persons ?? [];

  const filtered = useMemo(() => {
    let list = persons;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      list = list.filter(
        (p) =>
          p.display_name.toLowerCase().includes(q) ||
          p.person_id.toLowerCase().includes(q) ||
          p.aliases.some((a) => a.toLowerCase().includes(q)),
      );
    }
    list = [...list].sort((a, b) => {
      let cmp = 0;
      if (sortKey === "display_name") {
        cmp = a.display_name.localeCompare(b.display_name);
      } else if (sortKey === "claim_count") {
        cmp = a.claim_count - b.claim_count;
      } else if (sortKey === "evidence_count") {
        cmp = a.evidence_count - b.evidence_count;
      }
      return sortDir === "asc" ? cmp : -cmp;
    });
    return list;
  }, [persons, search, sortKey, sortDir]);

  const toggleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDir("asc");
    }
  };

  const sortLabel = (key: SortKey) => {
    const arrow = sortKey === key ? (sortDir === "asc" ? " ↑" : " ↓") : "";
    return t(`person_list.sort.${key}`) + arrow;
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-bold tracking-tight">{t("person_list.title")}</h2>
        <p className="text-sm text-muted-foreground">{t("person_list.desc")}</p>
      </div>

      {/* Search */}
      <div className="flex gap-2">
        <label htmlFor="person-list-search" className="sr-only">
          {t("person_list.search_label")}
        </label>
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            id="person-list-search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t("person_list.search_placeholder")}
            className="pl-9"
          />
        </div>
      </div>

      {isError && (
        <ErrorBanner message={t("person_list.error", { msg: error instanceof Error ? error.message : t("person_list.unknown_error") })} />
      )}

      {isLoading && <Spinner />}

      {!isLoading && (
        <section aria-live="polite">
          <p className="mb-4 text-sm text-muted-foreground">
            {t("person_list.total", { count: filtered.length.toLocaleString() })}
          </p>

          {filtered.length === 0 ? (
            <div className="rounded-lg border border-border bg-card p-8 text-center text-muted-foreground">
              {t("person_list.empty")}
            </div>
          ) : (
            <div className="rounded-lg border border-border overflow-hidden">
              <div className="overflow-x-auto">
              <table className="w-full table-fixed text-sm sm:table-auto">
                <thead>
                  <tr className="border-b border-border bg-muted">
                    <th className="w-[70%] px-2 py-2 text-left sm:w-auto sm:px-4">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-8 px-2 text-xs"
                        onClick={() => toggleSort("display_name")}
                      >
                        {sortLabel("display_name")}
                        <ArrowUpDown className="ml-1 h-3 w-3" />
                      </Button>
                    </th>
                    <th className="hidden px-4 py-2 text-left text-xs font-medium text-muted-foreground sm:table-cell">
                      {t("person_list.column.aliases")}
                    </th>
                    <th className="hidden px-4 py-2 text-right sm:table-cell">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-8 px-2 text-xs"
                        onClick={() => toggleSort("claim_count")}
                      >
                        {sortLabel("claim_count")}
                        <ArrowUpDown className="ml-1 h-3 w-3" />
                      </Button>
                    </th>
                    <th className="hidden px-4 py-2 text-right sm:table-cell">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-8 px-2 text-xs"
                        onClick={() => toggleSort("evidence_count")}
                      >
                        {sortLabel("evidence_count")}
                        <ArrowUpDown className="ml-1 h-3 w-3" />
                      </Button>
                    </th>
                    <th className="w-[76px] px-2 py-2 text-right sm:w-auto sm:px-4">
                      <span className="text-xs font-medium text-muted-foreground">
                        {t("person_list.column.actions")}
                      </span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((person) => (
                    <tr
                      key={person.person_id}
                      className="border-b border-border last:border-0 hover:bg-muted/50"
                    >
                      <td className="min-w-0 px-2 py-3 sm:px-4">
                        <div className="flex min-w-0 items-start gap-2">
                          <Users className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
                          <div className="min-w-0">
                            <span className="block truncate font-medium text-foreground">{person.display_name}</span>
                            <span className="block break-all text-xs font-mono text-muted-foreground sm:truncate">
                              {person.person_id}
                            </span>
                            <span className="mt-1 block text-xs text-muted-foreground sm:hidden">
                              {person.claim_count} {t("person_list.sort.claim_count")} · {person.evidence_count}{" "}
                              {t("person_list.sort.evidence_count")}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td className="hidden px-4 py-3 text-xs text-muted-foreground sm:table-cell">
                        {person.aliases.length > 0 ? person.aliases.join(", ") : "—"}
                      </td>
                      <td className="hidden px-4 py-3 text-right font-mono sm:table-cell">{person.claim_count}</td>
                      <td className="hidden px-4 py-3 text-right font-mono sm:table-cell">{person.evidence_count}</td>
                      <td className="px-2 py-3 text-right sm:px-4">
                        <Link
                          to={`/person/${encodeURIComponent(person.display_name)}`}
                          className="inline-flex min-h-[44px] items-center rounded-md bg-primary/10 px-3 py-1.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20 sm:min-h-0"
                        >
                          {t("person_list.view")}
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
