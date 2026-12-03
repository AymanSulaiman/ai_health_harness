-- One row per agent run, typed and flattened. Scores are in stg_trace_scores.
-- Runs traced before versions were derived (KAN-17) carry hand-set labels ('1', '2'); they
-- are mapped to the derived versions their prompts and config hash to, which are unchanged,
-- so old and new runs of the same agent count as one version.
select
    run_id,
    suite_run_id,
    test_case_id,
    dataset_version,
    case agent_version || '|' || prompt_version
        when '1|1' then '1-7498cb04'
        when '2|2' then '2-38347564'
        else agent_version
    end as agent_version,
    agent_model,
    case agent_version || '|' || prompt_version
        when '1|1' then '3863a53a'
        when '2|2' then 'e11e113a'
        else prompt_version
    end as prompt_version,
    judge_model,
    if(judge_prompt_version = '1', '250b8698', judge_prompt_version) as judge_prompt_version,
    input_tokens,
    output_tokens,
    latency_ms,
    len(tool_calls) as tool_call_count,
    to_json(tool_calls) as tool_calls,
    error.stage as error_stage,
    error.message as error_message,
    raw_output,
    parsed_output,
    created_at
from {{ source('raw', 'trace_events') }}
