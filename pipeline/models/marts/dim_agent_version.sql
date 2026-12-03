-- One row per agent version: the agent code, its prompt, the model it ran on and the dataset
-- it ran over. A change to any of them is a new version. Versions are ordered by first run,
-- and each one's predecessor is the version on the same dataset that first ran just before
-- it, so a version is only ever gated against one that saw the same notes.
with versions as (
    select
        agent_version || '|' || prompt_version || '|' || agent_model || '|' || dataset_version as agent_key,
        agent_version,
        prompt_version,
        agent_model,
        dataset_version,
        min(created_at) as first_run_at,
        max(created_at) as last_run_at,
        count(*) as run_count
    from {{ ref('stg_trace_events') }}
    group by all
)

select *, lag(agent_key) over (partition by dataset_version order by first_run_at) as previous_agent_key
from versions
