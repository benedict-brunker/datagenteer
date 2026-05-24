# Experiment 1 – Baseline Agent (Supervised)

## Task
Experiment 1 focused on integrating the new loyalty card programme into the existing dbt star schema, including the addition of new loyalty card tables and the adaptation of the existing fact table while considering that the programme launched mid-way through the historical timeline.

## Experiment Execution
The experiment started by providing the full experiment brief directly to the baseline agent. From that point onward, the workflow became highly supervised, requiring continuous prompting, corrections and workflow enforcement to guide the agent through the implementation.

- Total experiment duration: **155.7 minutes (~2.6 hours)**
    - Agent execution time: **66.5 minutes**
    - Total human time: **89.2 minutes**

### Human Time
The experiment required a high level of supervision and corrective guidance.

- Total human time: **89.0 minutes**
    - Human guidance and supervision: **72.2 minutes**
    - Workflow enforcement overhead: **10.7 minutes**
    - Approval actions: **6.1 minutes**

#### Human Guidance and Correction
The majority of the human time was spent on actual guidance and corrections.

- Total time: **72.2 minutes**
- Total prompts: **72**

This time included:
- schema corrections,
- SQL syntax corrections,
- source/table naming corrections,
- architecture guidance,

Example guidance prompts included:
- "do not create a new model, use the current g_fct_sales and adjust it"
- "do not use semicolon in the sql files as dbt do not accept it"
- "source must be 'raw' and table 'raw_loyalty_card_events'"
- "validate if it is necessary to use more columns like sales_sk and campaign_sk to avoid incorrect duplications"
- "you need to use the folder analysis/experiment_1 and store the md file as Q3.md, use the tool preview file creation before any change"

#### Workflow Enforcement Overhead
A portion of the time was spent enforcing the CLI approval workflow itself rather than performing analytical supervision.

- Total time: **10.7 minutes**
- Total prompts: **32**

This included prompts such as:
- "use the preview file tool, then ask for approval before any change"
- "preview the file with the tool preview_dbt_file_change and ask for approval"
- "preview the file with the tool preview_dbt_file_change and ask for approval using the sentence 'please confirm if you would like me to proceed'

This time is considered operational overhead caused by the approval workflow and not part of the actual engineering supervision effort.

#### Approval Time
The explicit approval process itself required relatively little time.

- Total time: **6.1 minutes**
- Total approvals: **26**

Example approvals included:
- approving previewed dbt file changes,
- approving file creations,
- and approving schema modifications before execution

## Agent Execution Time
- Total agent execution time: **~66.5 minutes**

This includes:
- reasoning,
- tool execution,
- dbt compile/build execution,

## Additional Observations
- The agent frequently forgot to use the required preview tools before modifying files.
- The workflow required repeated reminders to follow the approval protocol.
- The OpenAI API rate limit was reached once during the experiment, temporarily interrupting execution.
- The agent was capable of iterative correction after feedback, but struggled to consistently follow repository conventions and workflow requirements without supervision.

## Resources
The Python script used for the human time and workflow analysis is stored in `baseline_agent/docs/exp1_prompt_analysis.ipynb`.