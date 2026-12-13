# API de relecture du feedback IA (tâche 157, US 87)

Service `backend-ai` (port 8002). Toutes les requêtes exigent `Authorization: Bearer <token Supabase>`.

| Requête | Qui | Effet |
|---|---|---|
| `GET /api/ai/feedback?status=&submission_id=` | connecté | liste (le staff voit tout, une étudiante seulement ses feedbacks approuvés) |
| `GET /api/ai/feedback/{id}` | connecté | un feedback |
| `POST /api/ai/feedback` | staff | crée un brouillon `pending` (`student_id`, `assignment_id`, `submission_id`, `feedback_text`, `score` optionnel) |
| `PATCH /api/ai/feedback/{id}` | staff | modifie `feedback_text` et/ou `score` (0 à 100) |
| `POST /api/ai/feedback/{id}/approve` | staff | approuve (score obligatoire), définitif |
| `POST /api/ai/feedback/{id}/reject` | staff | rejette |

"staff" = profil actif avec le rôle `lecturer` ou `teaching_assistant`.

Erreurs : 401, 403, 404, 409 (déjà approuvé ou doublon), 400 (score manquant), 422 (entrée invalide), 502/503 (rien n'est enregistré).

## Dépendances non terminées
- `public.profiles` (tâches 218/220) doit exister avant `supabase/007_ai_feedback.sql`.
- Aucune table ne relie encore les enseignants aux cours : tout le staff voit tous les feedbacks.
- La génération du brouillon par l'IA et le statut "נבדק" de la remise (service courses) ne font pas partie de cette tâche.
- Écran : tâche 158. Affichage à l'étudiante : tâche 159.
