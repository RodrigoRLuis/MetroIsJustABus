import { useCallback, useState, type FormEvent } from "react";
import { useResource } from "../api/useResource";
import { useI18n } from "../i18n";
import {
  affecting,
  DisruptionBadge,
  DisruptionsUnavailable,
  ErrorNotice,
  Link,
  Loading,
  useConsultation,
} from "./shared";

/** Lines of the network and stop search (FR-INF-01, FR-INF-03). */
export function LinesPage() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const [nameInput, setNameInput] = useState("");
  const [query, setQuery] = useState("");

  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const stops = useResource(useCallback(() => network.listStops(query || undefined), [network, query]));
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));

  const search = (event: FormEvent) => {
    event.preventDefault();
    setQuery(nameInput.trim());
  };

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("page.lines.title")}</h2>
        <p>{t("page.lines.description")}</p>
        <p>
          <Link to="/disruptions">{t("consult.seeDisruptions")}</Link>
        </p>
        {disruptions.error && <DisruptionsUnavailable onRetry={disruptions.reload} />}

        <h3>{t("consult.lines")}</h3>
        {lines.error ? (
          <ErrorNotice error={lines.error} onRetry={lines.reload} />
        ) : lines.loading || !lines.data ? (
          <Loading />
        ) : lines.data.length === 0 ? (
          <p>{t("consult.noLines")}</p>
        ) : (
          <ul className="item-list">
            {lines.data.map((line) => (
              <li key={line.line_id}>
                <Link to={`/lines/${line.line_id}`}>
                  <strong className="line-code">{line.code}</strong> {line.name}
                </Link>{" "}
                <DisruptionBadge disruptions={affecting(disruptions.data, "line", line.line_id)} />
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-labelledby="stops-heading">
        <h3 id="stops-heading">{t("consult.stops")}</h3>
        <form className="search-form" role="search" onSubmit={search}>
          <label className="form-field">
            <span>{t("consult.stopSearch")}</span>
            <input
              className="form-input"
              type="search"
              maxLength={200}
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-primary">
            {t("consult.search")}
          </button>
        </form>
        {stops.error ? (
          <ErrorNotice error={stops.error} onRetry={stops.reload} />
        ) : stops.loading || !stops.data ? (
          <Loading />
        ) : stops.data.length === 0 ? (
          <p>{t("consult.noStops")}</p>
        ) : (
          <ul className="item-list">
            {stops.data.map((stop) => (
              <li key={stop.stop_id}>
                <Link to={`/stops/${stop.stop_id}`}>{stop.name}</Link>{" "}
                <DisruptionBadge disruptions={affecting(disruptions.data, "stop", stop.stop_id)} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
