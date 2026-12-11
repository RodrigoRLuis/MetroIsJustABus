import { useCallback, useMemo, useState } from "react";
import type { Disruption } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { useI18n } from "../i18n";
import { SubTabs } from "../shell/SubTabs";
import { ListSearch, useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";
import {
  affecting,
  affectingAny,
  DisruptionBadge,
  DisruptionsUnavailable,
  ErrorNotice,
  Link,
  Loading,
  useConsultation,
} from "./shared";

/**
 * Lines and stops of the network, one tab each at /lines and /stops (FR-INF-01, FR-INF-03; redesign-web-shell
 * TD-010). The tabs are links, so each list has its own address and the browser's back button moves between them.
 */
export function LinesPage({ tab }: { tab: "lines" | "stops" }) {
  const { t } = useI18n();
  const { network, navigate } = useConsultation();
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));
  const path = tab === "lines" ? "/lines" : "/stops";

  return (
    <>
      <SubTabs
        label={t("consult.tabs")}
        tabs={[
          { to: "/lines", label: t("consult.lines") },
          { to: "/stops", label: t("consult.stops") },
        ]}
        path={path}
        navigate={navigate}
      />
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("page.lines.title")}</h2>
        <p>{t("page.lines.description")}</p>
        {disruptions.error && <DisruptionsUnavailable onRetry={disruptions.reload} />}

        {tab === "lines" ? <LinesTab disruptions={disruptions.data} /> : <StopsTab disruptions={disruptions.data} />}
      </section>
    </>
  );
}

function LinesTab({ disruptions }: { disruptions: Disruption[] | null }) {
  const { t } = useI18n();
  const { network } = useConsultation();
  const lines = useResource(useCallback(() => network.listLines(), [network]));
  // The lines come whole from the server, which has no name filter: the search runs here (redesign-web-shell TD-014).
  const { results, query, form, noMatch } = useListSearch(
    lines.data,
    (line) => `${line.code} ${line.name}`,
    t("consult.lineSearch")
  );
  const { visible, more, listRef } = useShowMore(results, query);

  return (
    <>
      <h3>{t("consult.lines")}</h3>
      {form}
      {lines.error ? (
        <ErrorNotice error={lines.error} onRetry={lines.reload} />
      ) : lines.loading || !lines.data || !results ? (
        <Loading />
      ) : lines.data.length === 0 ? (
        <p>{t("consult.noLines")}</p>
      ) : results.length === 0 ? (
        noMatch
      ) : (
        <>
          {/* A table, so the codes, the links and the disruption notes line up under their headings (TD-014). */}
          <div className="table-scroll">
            <table className="data-table line-table">
              <thead>
                <tr>
                  <th scope="col">{t("consult.col.code")}</th>
                  <th scope="col">{t("consult.col.line")}</th>
                  <th scope="col">{t("consult.col.disruptions")}</th>
                </tr>
              </thead>
              <tbody ref={listRef}>
                {visible.map((line) => (
                  <tr key={line.line_id}>
                    <th scope="row">
                      <span className="line-code">{line.code}</span>
                    </th>
                    <td>
                      <span className="line-table__name" title={line.name}>
                        <Link to={`/lines/${line.line_id}`}>{line.name}</Link>
                      </span>
                    </td>
                    <td>
                      <DisruptionBadge compact disruptions={affecting(disruptions, "line", line.line_id)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {more}
        </>
      )}
    </>
  );
}

function StopsTab({ disruptions }: { disruptions: Disruption[] | null }) {
  const { t } = useI18n();
  const { network } = useConsultation();
  const [nameInput, setNameInput] = useState("");
  const [query, setQuery] = useState("");
  const stops = useResource(useCallback(() => network.listStops(query || undefined), [network, query]));
  const { visible, more, listRef } = useShowMore(stops.data, query);
  // A stop is affected by its own disruptions and by those of every line serving it: a cancelled line leaves its
  // stops without that service (redesign-web-shell TD-010). Without the lines, only the stop's own ones show.
  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const linesAt = useMemo(() => {
    const byStop = new Map<string, string[]>();
    for (const line of lines.data ?? []) {
      for (const { stop_id } of line.stops) {
        byStop.set(stop_id, [...(byStop.get(stop_id) ?? []), line.line_id]);
      }
    }
    return byStop;
  }, [lines.data]);

  return (
    <>
      <h3>{t("consult.stops")}</h3>
      {/* The server searches the stops by name (FR-INF-03); the form is the shared sticky one (TD-014). */}
      <ListSearch
        label={t("consult.stopSearch")}
        value={nameInput}
        onChange={setNameInput}
        onSubmit={() => setQuery(nameInput.trim())}
      />
      {stops.error ? (
        <ErrorNotice error={stops.error} onRetry={stops.reload} />
      ) : stops.loading || !stops.data ? (
        <Loading />
      ) : stops.data.length === 0 ? (
        <p>{t("consult.noStops")}</p>
      ) : (
        <>
          {/* The same table as the lines (TD-010): the stop's name is the link, its disruptions beside it. */}
          <div className="table-scroll">
            <table className="data-table line-table stop-table">
              <thead>
                <tr>
                  <th scope="col">{t("consult.col.stop")}</th>
                  <th scope="col">{t("consult.col.disruptions")}</th>
                </tr>
              </thead>
              <tbody ref={listRef}>
                {visible.map((stop) => (
                  <tr key={stop.stop_id}>
                    <th scope="row">
                      <span className="line-table__name" title={stop.name}>
                        <Link to={`/stops/${stop.stop_id}`}>{stop.name}</Link>
                      </span>
                    </th>
                    <td>
                      <DisruptionBadge
                        compact
                        disruptions={affectingAny(disruptions, [
                          ["stop", stop.stop_id],
                          ...(linesAt.get(stop.stop_id) ?? []).map((lineId): ["line", string] => ["line", lineId]),
                        ])}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {more}
        </>
      )}
    </>
  );
}
