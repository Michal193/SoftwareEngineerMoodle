# Dashboard & Analytics Load Test - Task #154

## Scope
Isolated local benchmark verifying /api/analytics/tasks load handling, client-side filtering/sorting, and average calculation stay under the 2 s NFR target.

## Run
```sh
node frontend/src/features/analytics/dashboardPerformance.test.mjs
```
