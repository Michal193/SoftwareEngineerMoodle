# API de relecture du feedback IA (tâche 157, US 87)

Service `backend-ai` (port 8002). Toutes les requêtes exigent `Authorization: Bearer <token Supabase>`.

| Requête | Qui | Effet |
|---|---|---|
| `GET /api/ai/feedback?status=&submission_id=` | connecté | liste (le staff voit les feedbacks de ses cours, une étudiante seulement ses feedbacks approuvés) |
| `GET /api/ai/feedback/{id}` | connecté | un feedback |
| `POST /api/ai/feedback` | staff | crée un brouillon `pending`, seulement pour une étudiante inscrite au cours, sinon 403 (`student_id`, `course_id`, `assignment_id`, `submission_id`, `feedback_text`, `score` optionnel) |
| `PATCH /api/ai/feedback/{id}` | staff | modifie `feedback_text` et/ou `score` (0 à 100) |
| `POST /api/ai/feedback/{id}/approve` | staff | approuve (score obligatoire), définitif |
| `POST /api/ai/feedback/{id}/reject` | staff | rejette |

"staff" = profil actif avec le rôle `lecturer` ou `teaching_assistant`, inscrit comme staff du cours dans `course_memberships`. Le feedback d'un autre cours est invisible (404).

Erreurs : 401, 403, 404, 409 (déjà approuvé ou doublon), 400 (score manquant), 422 (entrée invalide), 502/503 (rien n'est enregistré).

## Dépendances non terminées
- `004_profiles.sql` et `202612140002_course_memberships.sql` doivent être exécutés avant `supabase/202612160002_ai_feedback.sql`.
- Les lignes de `course_memberships` sont saisies par l'administrateur : sans inscription, le staff ne voit aucun feedback.
- La génération du brouillon par l'IA et le statut "נבדק" de la remise (service courses) ne font pas partie de cette tâche.
- Écran du staff : tâche 158, accessible par le bouton « אישור משוב AI » (branché à la tâche 159).
- Tâche 159 : l'étudiante voit ses feedbacks approuvés dans « ציון ומשוב מאושר » (`GET /api/ai/feedback?status=approved`). La protection est assurée par les règles RLS.
- Aucun écran ne crée encore de brouillon : il faut passer par `POST /api/ai/feedback`.
