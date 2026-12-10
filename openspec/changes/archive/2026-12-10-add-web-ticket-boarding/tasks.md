# Tasks: Board a Trip with a Ticket

## 1. Ticketing API client

- [x] 1.1 Add `ValidationInput`, `Validation` and `validate()` to `TicketingClient` (`web/src/api/ticketing.ts`): `POST /api/v1/validations` with the token and the Idempotency-Key, sent once with a 2 s timeout. Verify with `test_nfr_com_05_boarding_times_out_after_2_s_without_retry` in `web/src/api/ticketing.test.ts`. No contract change. (Refs: FR-VAL-01, FR-VAL-06, NFR-COM-05, TD-002)

## 2. Simulated validator

- [x] 2.1 Add the trip and stop rules in `web/src/tickets/boarding.ts` (`runningTrips`, `boardingStops`, `nextStop`, diversion alternatives) and the `BoardTicket` panel (`web/src/tickets/BoardTicket.tsx`): line, running trip from yesterday's and today's service days, stop preselected to the next one. Verify with `test_fr_val_01_passenger_boards_running_trip`, `test_fr_val_05_diversion_offers_the_alternative_stop`, `test_fr_val_01_no_running_trip_message` and `test_nfr_dat_03_boarding_reads_yesterday_and_today`. (Refs: FR-VAL-01, FR-VAL-05, NFR-DAT-03, TD-001)
- [x] 2.2 Show Board in `TicketsPage` only on a passenger's issued tickets with journeys left. Verify with `test_nfr_sec_01_board_only_on_usable_passenger_tickets`. (Refs: FR-TKT-06, FR-TKT-08, NFR-SEC-01, TD-001)

## 3. Attempt and answers

- [x] 3.1 Save the boarding attempt per account in session storage before sending, and map answers as in TD-002: decided (the ticket list reloads), failed with Choose again, unconfirmed with Try again resending the same key and body, `401` ending the session and keeping the attempt. Verify with `test_fr_val_06_unconfirmed_boarding_retried_with_same_key`, `test_fr_val_06_unconfirmed_boarding_survives_reload`, `test_fr_val_06_double_click_sends_once`, `test_fr_val_01_stop_outside_trip_and_not_found_shown` and `test_nfr_sec_01_boarding_401_expires_session_and_keeps_intent`. (Refs: FR-VAL-06, FR-OCC-02, NFR-COM-06, NFR-SEC-01, TD-002)
- [x] 3.2 Add the `board.*` texts in `en.ts` and `pt.ts`, with one sentence per rejection reason and the code for an unknown one. Verify with `test_fr_val_03_each_rejection_reason_translated` and `test_nfr_usa_04_boarding_in_portuguese`. (Refs: FR-VAL-03, NFR-USA-04, TD-003)

## 4. Verification and review evidence

- [x] 4.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect broken window, stop, key-reuse, timeout and mapping logic, and run `openspec validate add-web-ticket-boarding --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] 4.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the draft pull request for issue #152 on `feat/add-web-ticket-boarding`, with green CI, a teammate's approval and the Ticketing owner's review of the contract use.
- Archive `add-web-ticket-boarding` as the last commit of the implementation PR, once a human asks.
