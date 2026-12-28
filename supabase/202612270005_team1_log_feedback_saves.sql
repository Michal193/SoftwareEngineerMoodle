-- AB#279 (US 115): every save of a grade or feedback adds a row to public.grade_audit_logs.
-- Run in Supabase -> SQL Editor AFTER 202612160002_ai_feedback.sql (AI team) and
-- 202612270003_team1_grade_audit_log.sql (AB#278). Safe to re-run.
--
-- How: a trigger on public.ai_feedback, where the lecturer's grade and feedback are saved.
-- Agreed with Rachel (AI team, 27/12). Nothing else in her table or code changes.
--   * AFTER INSERT OR UPDATE: creating, editing, approving and rejecting are all logged, with the
--     final values (the table's own BEFORE UPDATE trigger already ran). A save with no change too.
--   * The "before" values come from the row itself (OLD), never from the request.
--   * Same transaction: if the log row cannot be written, the grade is not saved either.
--   * security definer: users have no right to write to the log, only the trigger does.
--   * WHO is auth.uid(), from the token. So a change without a signed-in user (for example an
--     UPDATE in the SQL Editor) is refused: there is nobody to log.
--   * WHO MAY SAVE is already decided by the RLS policies of ai_feedback, before this trigger.
--
-- Why not log_grade_save() of AB#278: it needs a matching row in public.assignments, and
-- ai_feedback.assignment_id is free text. It stays for a future save inside backend-courses.
--
-- Only ai_feedback is covered. Nothing in the system writes to public.grades today.
begin;

-- Two more actions, next to the existing ones.
alter table public.grade_audit_logs drop constraint if exists grade_audit_logs_action_check;
alter table public.grade_audit_logs add constraint grade_audit_logs_action_check
  check (action in ('grade_change', 'feedback_change', 'resave', 'approve', 'reject'));

create or replace function public.log_ai_feedback_save()
returns trigger language plpgsql security definer set search_path = '' as $$
declare
  before_grade    numeric;
  before_feedback text;
  new_action      text;
begin
  if tg_op = 'UPDATE' then
    before_grade := old.score;
    before_feedback := old.feedback_text;
    if new.status is distinct from old.status then
      -- Back to 'pending' is not an action of its own: it happens when a rejected feedback is edited.
      new_action := case new.status when 'approved' then 'approve' when 'rejected' then 'reject' end;
    end if;
  end if;

  if new_action is null then
    new_action := case
      when new.score is distinct from before_grade then 'grade_change'
      when new.feedback_text is distinct from before_feedback then 'feedback_change'
      else 'resave'
    end;
  end if;

  insert into public.grade_audit_logs (submission_id, assignment_id, student_id, actor_user_id, action,
                                       previous_grade, new_grade, previous_feedback, new_feedback)
  values (new.submission_id, new.assignment_id, new.student_id::text, auth.uid(), new_action,
          before_grade, new.score, before_feedback, new.feedback_text);
  return null; -- the result of an AFTER trigger is ignored
end;
$$;

comment on function public.log_ai_feedback_save() is
  'AB#279: logs every save of ai_feedback in grade_audit_logs, in the same transaction.';
revoke all on function public.log_ai_feedback_save() from public, anon, authenticated, service_role;

drop trigger if exists ai_feedback_grade_audit on public.ai_feedback;
create trigger ai_feedback_grade_audit
  after insert or update on public.ai_feedback
  for each row execute function public.log_ai_feedback_save();

commit;
