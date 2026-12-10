import { useCallback, useMemo, useState } from "react";
import type { Trip } from "../api/coreNetwork";
import { useResource } from "../api/useResource";
import { ErrorNotice, Loading, useConsultation } from "../consultation/shared";
import { lisbonDate } from "../format/time";
import { useI18n } from "../i18n";
import { boardingStops, nextStop, runningTrips } from "./boarding";

const DAY_MS = 86_400_000;

export interface BoardingChoice {
  tripId: string;
  stopId: string;
}

/**
 * The simulated validator at the bus door (FR-VAL-01, TD-001): the passenger picks a line, one of its trips
 * running now and the stop where they board. Ticketing decides; the form only offers what it can accept.
 */
export function BoardTicket({
  ticketName,
  busy,
  onBoard,
  onCancel,
}: {
  ticketName: string;
  busy: boolean;
  onBoard: (choice: BoardingChoice) => void;
  onCancel: () => void;
}) {
  const { t } = useI18n();
  const { network, nowSeconds } = useConsultation();
  const [lineId, setLineId] = useState("");
  const [tripId, setTripId] = useState("");
  const [stopId, setStopId] = useState("");

  const lines = useResource(useCallback(() => network.listLines(), [network]));
  const stops = useResource(useCallback(() => network.listStops(), [network]));
  // A trip past midnight belongs to yesterday's service day, so both days are read (NFR-DAT-03).
  const trips = useResource(
    useMemo(() => {
      if (!lineId) {
        return null;
      }
      return async () => {
        const nowMs = nowSeconds() * 1000;
        const today = lisbonDate(new Date(nowMs));
        const yesterday = lisbonDate(new Date(Date.parse(`${today}T12:00:00Z`) - DAY_MS));
        const { trips: found } = await network.listTripsInRange({ lineId, from: yesterday, to: today });
        return runningTrips(found, nowMs);
      };
    }, [network, lineId, nowSeconds])
  );

  const stopName = (id: string) => stops.data?.find((stop) => stop.stop_id === id)?.name ?? id;
  const trip: Trip | undefined = trips.data?.find((candidate) => candidate.trip_id === tripId);
  const choices = trip ? boardingStops(trip) : [];

  const chooseLine = (value: string) => {
    setLineId(value);
    setTripId("");
    setStopId("");
  };
  const chooseTrip = (value: string) => {
    setTripId(value);
    const chosen = trips.data?.find((candidate) => candidate.trip_id === value);
    setStopId(chosen ? nextStop(boardingStops(chosen), nowSeconds() * 1000) : "");
  };

  const tripLabel = (candidate: Trip) => {
    const first = [...candidate.stops].sort((a, b) => a.sequence - b.sequence)[0];
    const last = [...candidate.stops].sort((a, b) => b.sequence - a.sequence)[0];
    return `${first.local_time} ${stopName(first.stop_id)} → ${stopName(last.stop_id)}`;
  };

  return (
    <div className="purchase-confirm" role="group" aria-label={`${t("board.title")} ${ticketName}`}>
      <p>{t("board.simulatedNote")}</p>
      <div className="form-stack">
        <label className="form-field">
          <span>{t("board.line")}</span>
          <select className="form-input" value={lineId} onChange={(e) => chooseLine(e.target.value)}>
            <option value="">{t("board.chooseLine")}</option>
            {(lines.data ?? []).map((line) => (
              <option key={line.line_id} value={line.line_id}>
                {line.code} {line.name}
              </option>
            ))}
          </select>
        </label>
        {lines.error && <ErrorNotice error={lines.error} onRetry={lines.reload} />}

        {lineId &&
          (trips.error ? (
            <ErrorNotice error={trips.error} onRetry={trips.reload} />
          ) : trips.loading || !trips.data ? (
            <Loading />
          ) : trips.data.length === 0 ? (
            <p role="status">{t("board.noTrips")}</p>
          ) : (
            <label className="form-field">
              <span>{t("board.trip")}</span>
              <select className="form-input" value={tripId} onChange={(e) => chooseTrip(e.target.value)}>
                <option value="">{t("board.chooseTrip")}</option>
                {trips.data.map((candidate) => (
                  <option key={candidate.trip_id} value={candidate.trip_id}>
                    {tripLabel(candidate)}
                  </option>
                ))}
              </select>
            </label>
          ))}

        {trip && (
          <label className="form-field">
            <span>{t("board.stop")}</span>
            <select className="form-input" value={stopId} onChange={(e) => setStopId(e.target.value)}>
              {choices.map((choice) => (
                <option key={choice.stopId} value={choice.stopId}>
                  {stopName(choice.stopId)}
                </option>
              ))}
            </select>
          </label>
        )}
        <div className="btn-row">
          <button
            type="button"
            className="btn-primary"
            disabled={busy || !tripId || !stopId}
            onClick={() => onBoard({ tripId, stopId })}
          >
            {t("board.validate")}
          </button>
          <button type="button" className="btn-secondary" onClick={onCancel}>
            {t("tickets.cancel")}
          </button>
        </div>
      </div>
    </div>
  );
}
