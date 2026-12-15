-- HR Interviewer Agent: database setup.
-- Paste this whole file into the Supabase SQL editor and click Run. Safe to run again.

create table if not exists candidates (
  id                  uuid primary key default gen_random_uuid(),
  created_at          timestamptz not null default now(),
  -- entered by HR
  name                text not null,
  email               text not null,
  role                text not null default 'AI Engineer',
  resume_path         text,
  resume_text         text,
  -- entered by the candidate in the form (salaries are annual INR)
  experience_years    numeric(3,1) check (experience_years between 0 and 6),
  current_ctc         bigint check (current_ctc >= 0),
  expected_ctc        bigint check (expected_ctc >= 0),
  notice_period_days  int check (notice_period_days >= 0),
  current_location    text,
  open_to_relocate    text check (open_to_relocate in ('yes', 'no', 'depends')),
  form_submitted_at   timestamptz
);

create table if not exists interviews (
  id                  uuid primary key default gen_random_uuid(),
  candidate_id        uuid not null unique references candidates (id) on delete cascade,
  token               text not null unique,
  status              text not null default 'invited'
                      check (status in ('invited', 'in_progress', 'completed', 'abandoned')),
  stage               text not null default 'verify'
                      check (stage in ('verify', 'assess', 'salary', 'close')),
  question_id         text,
  -- what the candidate said in the interview (kept apart from the form answers)
  stated              jsonb not null default '{}'::jsonb,
  created_at          timestamptz not null default now(),
  updated_at          timestamptz not null default now(),
  completed_at        timestamptz,
  -- the human decision (the AI's recommendation lives in scorecards)
  final_decision      text check (final_decision in ('proceed', 'hold', 'reject')),
  decided_by          text,
  decision_note       text,
  decided_at          timestamptz
);

create table if not exists messages (
  id             bigint generated always as identity primary key,
  interview_id   uuid not null references interviews (id) on delete cascade,
  seq            int not null,
  sender         text not null check (sender in ('candidate', 'agent')),
  content        text not null,
  question_id    text,
  input_mode     text check (input_mode in ('text', 'voice')),
  source         text check (source in ('llm', 'script')),
  client_msg_id  text,
  reply_to       bigint unique references messages (id) on delete cascade,
  created_at     timestamptz not null default now(),
  unique (interview_id, seq),
  unique (interview_id, client_msg_id)
);

-- Columns added after the first setup. "add column if not exists" keeps existing data.
alter table messages add column if not exists metrics jsonb;          -- response time, later voice
alter table interviews add column if not exists session_key text;      -- refresh resumes, closed tab does not
alter table interviews add column if not exists environment_check jsonb;
alter table interviews add column if not exists consented_at timestamptz;
alter table interviews add column if not exists consent_version text;
alter table interviews add column if not exists allow_typing boolean not null default false;

create table if not exists salary_bands (
  role     text not null,
  level    text not null check (level in ('fresher', '0-2', '2-4', '4-6')),
  min_ctc  bigint not null,
  max_ctc  bigint not null check (max_ctc >= min_ctc),
  primary key (role, level)
);

create table if not exists scorecards (
  interview_id    uuid primary key references interviews (id) on delete cascade,
  data            jsonb not null,
  recommendation  text not null check (recommendation in ('proceed', 'hold', 'reject')),
  created_at      timestamptz not null default now()
);

-- HR's interview templates for a role, and which one is the default.
create table if not exists template_settings (
  role  text primary key,
  data  jsonb not null default '{}'::jsonb
);

-- Jobs HR added. The one that comes with the app is described in company.yaml. A job's salary
-- bands and templates are filed under its name.
create table if not exists jobs (
  name        text primary key,
  about       text not null default '',
  created_at  timestamptz not null default now()
);

create unique index if not exists jobs_name_any_case on jobs (lower(name));

-- Saves a job and its salary bands, both or neither. A new job never replaces one: a taken name
-- is refused (HTTP 409). p_about null leaves the jobs table alone (the built-in job).
create or replace function save_job(p_name text, p_about text, p_bands jsonb, p_new boolean)
returns void language plpgsql set search_path = public as $$
begin
  if p_new then
    insert into jobs (name, about) values (p_name, p_about);
  elsif p_about is not null then
    update jobs set about = p_about where name = p_name;
    if not found then raise exception 'job not found' using errcode = 'P0002'; end if;
  end if;
  insert into salary_bands (role, level, min_ctc, max_ctc)
  select p_name, b.key, (b.value->>'min_ctc')::bigint, (b.value->>'max_ctc')::bigint
    from jsonb_each(p_bands) b
  on conflict (role, level)
    do update set min_ctc = excluded.min_ctc, max_ctc = excluded.max_ctc;
end $$;

create table if not exists flags (
  id             bigint generated always as identity primary key,
  interview_id   uuid not null references interviews (id) on delete cascade,
  type           text not null check (type in ('evasive', 'salary_out_of_band')),
  evidence       text not null,
  message_id     bigint references messages (id) on delete cascade,
  status         text not null default 'open' check (status in ('open', 'approved', 'rejected')),
  decided_by     text,
  decision_note  text,
  decided_at     timestamptz,
  created_at     timestamptz not null default now()
);

-- HR's switch for the photo taken before the interview.
alter table interviews add column if not exists photo_check boolean not null default true;

-- Flag types added later.
alter table flags drop constraint if exists flags_type_check;
alter table flags add constraint flags_type_check
  check (type in ('evasive', 'salary_out_of_band', 'distress', 'conduct', 'correction'));

-- Saves a candidate message. Sending the same client_msg_id twice returns the first one.
drop function if exists add_candidate_message(uuid, text, text, text);
create or replace function add_candidate_message(
  p_interview uuid, p_content text, p_client_msg_id text, p_input_mode text,
  p_metrics jsonb default null
) returns messages language plpgsql set search_path = public as $$
declare
  result messages;
begin
  perform 1 from interviews where id = p_interview for update;
  if not found then raise exception 'interview not found'; end if;

  select * into result from messages
   where interview_id = p_interview and client_msg_id = p_client_msg_id;
  if found then return result; end if;

  if not exists (select 1 from interviews
                  where id = p_interview and status = 'in_progress') then
    raise exception 'interview is not in progress';
  end if;

  insert into messages
    (interview_id, seq, sender, content, question_id, input_mode, client_msg_id, metrics)
  select p_interview,
         coalesce(max(m.seq), 0) + 1,
         'candidate', p_content,
         (select question_id from interviews where id = p_interview),
         p_input_mode, p_client_msg_id, p_metrics
    from messages m where m.interview_id = p_interview
  returning * into result;
  return result;
end $$;

-- Saves the interviewer's reply and moves the interview on, both or neither.
-- p_reply_to is null only for the opening greeting. A second reply is ignored.
create or replace function save_agent_turn(
  p_interview uuid, p_reply_to bigint, p_content text, p_question_id text,
  p_source text, p_stage text, p_status text
) returns messages language plpgsql set search_path = public as $$
declare
  result messages;
begin
  perform 1 from interviews where id = p_interview for update;
  if not found then raise exception 'interview not found'; end if;

  if p_reply_to is null then
    select * into result from messages
     where interview_id = p_interview order by seq limit 1;
  else
    select * into result from messages
     where interview_id = p_interview and reply_to = p_reply_to;
  end if;
  if found then return result; end if;

  insert into messages (interview_id, seq, sender, content, question_id, source, reply_to)
  select p_interview, coalesce(max(m.seq), 0) + 1, 'agent', p_content, p_question_id,
         p_source, p_reply_to
    from messages m where m.interview_id = p_interview
  returning * into result;

  update interviews
     set stage = p_stage,
         question_id = p_question_id,
         status = p_status,
         updated_at = now(),
         completed_at = case when p_status = 'completed' then now() else completed_at end
   where id = p_interview;
  return result;
end $$;

-- Only the backend (secret key) may touch the data. Row level security with no
-- policies blocks the public key completely.
alter table candidates   enable row level security;
alter table interviews   enable row level security;
alter table messages     enable row level security;
alter table salary_bands enable row level security;
alter table scorecards   enable row level security;
alter table flags        enable row level security;
alter table template_settings enable row level security;
alter table jobs         enable row level security;

grant usage on schema public to service_role;
grant all on candidates, interviews, messages, salary_bands, scorecards, flags, template_settings, jobs
  to service_role;
grant usage, select on all sequences in schema public to service_role;
revoke execute on function add_candidate_message(uuid, text, text, text, jsonb) from public, anon, authenticated;
revoke execute on function save_agent_turn(uuid, bigint, text, text, text, text, text) from public, anon, authenticated;
grant execute on function add_candidate_message(uuid, text, text, text, jsonb) to service_role;
grant execute on function save_agent_turn(uuid, bigint, text, text, text, text, text) to service_role;
revoke execute on function save_job(text, text, jsonb, boolean) from public, anon, authenticated;
grant execute on function save_job(text, text, jsonb, boolean) to service_role;

-- Private storage for resume PDFs (5 MB limit).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('resumes', 'resumes', false, 5242880, array['application/pdf'])
on conflict (id) do nothing;

-- Private storage for voice answers (10 MB a file).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('recordings', 'recordings', false, 10485760, array['audio/wav'])
on conflict (id) do nothing;

-- Private storage for the photo taken before an interview (2 MB).
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('photos', 'photos', false, 2097152, array['image/jpeg'])
on conflict (id) do nothing;

-- Mock salary bands, annual INR. Replace with the real sheet.
insert into salary_bands (role, level, min_ctc, max_ctc) values
  ('AI Engineer', 'fresher',  600000, 1000000),
  ('AI Engineer', '0-2',      800000, 1400000),
  ('AI Engineer', '2-4',     1400000, 2400000),
  ('AI Engineer', '4-6',     2400000, 3800000)
on conflict (role, level) do nothing;

notify pgrst, 'reload schema';
