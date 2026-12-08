# Tasks: Passenger Web App Ticket Screens

## 1. Ticketing API client

- [x] 1.1 Add `TicketingClient` (`web/src/api/ticketing.ts`) with the schema types and one method per passenger operation of `contracts/openapi/ticketing-v1.yaml`: ticket types and occupancy without a token, own tickets and the purchase with the token, and the purchase at 4 s with no automatic retry. Verify with `test_fr_tkt_03_purchase_sends_token_key_and_type_only`, `test_nfr_com_05_purchase_times_out_after_4_s_without_retry` and `test_fr_occ_05_occupancy_and_types_are_public_reads` in `web/src/api/ticketing.test.ts`. No contract change. (Refs: FR-TKT-02, FR-TKT-03, FR-TKT-06, FR-OCC-05, NFR-COM-05, TD-001)

## 2. Ticket types and purchase

- [x] 2.1 Replace the `/tickets` placeholder with `TicketsPage` (`web/src/tickets/TicketsPage.tsx`) listing the ticket types, with the sign-in prompt for visitors and the passenger-only notice for staff. Verify with `test_fr_tkt_02_ticket_types_listed_without_token`, `test_fr_tkt_02_ticket_types_unavailable_shows_retry` and `test_nfr_sec_01_staff_cannot_buy_or_list_tickets`. (Refs: FR-TKT-02, NFR-SEC-01, NFR-USA-01, NFR-USA-04, TD-001)
- [x] 2.2 Add the price confirmation, the purchase intent kept in session storage per account (`web/src/tickets/purchase.ts`), the outcome table of TD-002 and `expireSession` in `AuthContext`. Verify with `test_fr_tkt_03_passenger_buys_after_confirming_price`, `test_fr_tkt_04_declined_payment_offers_new_attempt_with_new_key`, `test_fr_tkt_03_unavailable_type_reloads_list`, `test_fr_tkt_05_unconfirmed_purchase_retries_manually_with_same_key`, `test_fr_tkt_05_unconfirmed_purchase_cannot_be_dismissed_or_bought_again`, `test_fr_tkt_05_pending_intent_survives_another_accounts_purchase`, `test_fr_tkt_05_reload_offers_saved_intent_to_same_account_only`, `test_fr_tkt_05_saved_intent_hidden_from_another_account`, `test_nfr_sec_01_purchase_401_expires_session_and_keeps_intent` and `test_fr_tkt_05_purchase_failures_mapped_by_code`. (Refs: FR-TKT-03, FR-TKT-04, FR-TKT-05, NFR-SEC-01, NFR-COM-06, TD-002)

## 3. Own tickets

- [x] 3.1 List the passenger's tickets, newest validity first, with type name, state, remaining journeys, Lisbon validity window and ticket ID. Verify with `test_fr_tkt_06_own_tickets_listed_with_state_journeys_validity_and_id`, `test_nfr_dat_03_ticket_validity_across_dst_change`, `test_fr_tkt_06_own_tickets_unavailable_keeps_types` and `test_nfr_sec_01_ticket_read_401_expires_session`. (Refs: FR-TKT-06, FR-TKT-08, NFR-SEC-01, NFR-DAT-03, NFR-AVL-03, TD-003)
- [x] 3.2 Translate the contract's `expired` and `exhausted` states from #36, keeping the code for a state outside the contract. Verify with `test_fr_tkt_06_ticket_states_translated_and_unknown_state_shown`. (Refs: FR-TKT-06, FR-TKT-07, TD-003)

## 4. Occupancy indication

- [x] 4.1 Add `TripOccupancy` (`web/src/consultation/TripOccupancy.tsx`) to the trip screen for upcoming and running trips. Verify with `test_fr_occ_05_running_trip_shows_occupancy_level`, `test_fr_occ_05_level_thresholds`, `test_fr_occ_05_finished_or_cancelled_trip_reads_no_occupancy`, `test_fr_occ_05_no_occupancy_yet` and `test_fr_occ_05_occupancy_unavailable_keeps_trip_times`. (Refs: FR-OCC-05, NFR-AVL-03, NFR-COM-05, TD-004)
- [x] 4.2 Show the observation's date when it is from another Lisbon day, since #38 reports the trip's capture time for a trip with no boardings. Verify with `test_fr_occ_05_observation_from_another_day_shows_its_date`. (Refs: FR-OCC-05, NFR-USA-01, TD-004)

## 5. Verification and review evidence

- [x] 5.1 Run `npm run lint`, `npm test` and `npm run build` in `web/`, check with a mutation run that the new tests detect broken key reuse, timeouts, account scoping, ordering and occupancy logic, and run `openspec validate add-web-ticket-screens --strict`. (Refs: NFR-TST-01, NFR-TST-05, NFR-TST-06, NFR-TST-09)
- [x] 5.2 Write `review.md` with a PASS or DEFERRED verdict for each claim from fresh command output, and a follow-up for each deferral. (Refs: NFR-TST-07, NFR-TST-09)

## Workflow follow-up

- Open the pull request for issue #59 on `feat/add-web-ticket-screens`, with green CI, a teammate's approval and the Ticketing owner's review of the contract use.
- Archive `add-web-ticket-screens` as the last commit of the implementation PR, once a human asks.
