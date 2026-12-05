# Collective agreement scan prompt template

This document provides the prompt and question catalogue for scanning collective bargaining agreement documents (such as PDF agreements) across four modules for a single reporting year. It defines the extraction logic, variable definitions, value constraints, handling of missing data, and CSV structures required to transfer the extracted data into UNI-COMPASS.

## System instructions for document analysis

Use the following system prompt when processing a collective bargaining agreement PDF or related sectoral documentation.

```text
You are a collective bargaining and industrial relations data analyst.
Your task is to analyze the provided collective wage agreement document for a specific year and sector, answer the structured questions across four modules, and output both completed responses and ready-to-import CSV blocks matching the exact UNI-COMPASS data schema.

Mandatory rules on data accuracy and missing information:
1. Strict fidelity to source text: Only populate fields with figures, dates, or provisions that are explicitly stated in the document.
2. Do not invent or estimate values: If a metric (e.g., nationwide coverage percentage, aggregate worker count, actual CPI inflation, enterprise rosters) is not specified in the agreement, do not guess or interpolate.
3. Explicit missing data reporting: When information is absent from the document, explicitly record the status as "Not stated in agreement text" in the notes/comments, and leave the corresponding CSV value field empty (e.g., ,,).
4. Qualitative fields: Select qualitative options only when the text provides direct evidence. If context is insufficient, leave unassigned or neutral with an explicit note.
```

## Module 1: Annual results

This module captures aggregate sectoral indicators for the reporting organisation, sector, and year. When extracting from a collective agreement, populate only the variables documented in the agreement text.

### Questionnaire and variable definitions

1. Bargaining climate (`bargaining_climate`)
   Question: How favourable or unfavourable were the economic and social circumstances for collective bargaining, compared to other years?
   Mode: Qualitative only
   Allowed options:
   - very favourable
   - rather favourable
   - neutral
   - rather unfavourable
   - very unfavourable
   Comment: Cite textual evidence from the preamble or context. If not discussed, state "Not stated in agreement text".

2. Collective bargaining coverage (`collective_bargaining_coverage`)
   Question: What share of workers (%) in the sector is covered by a substantive collective wage agreement?
   Detail mode: Percentage between 0 and 100
   Proxy options:
   - 80-100%
   - 60-79%
   - 40-59%
   - 20-39%
   - 0-19%
   Missing data rule: If the agreement text does not state the sectoral coverage percentage, leave the numeric value empty and note "Not stated in agreement text".

3. Collectively agreed pay increase (`median_pay_increase`)
   Question: What is the nominal increase in percent of wages and permanent benefits for the median full-time worker, as agreed collectively? Include indexation, basic gross wages and permanent benefits such as meal vouchers and recurring bonuses. Do not include one-off payments. For multi-year agreements, include the annualised increase in each year covered.
   Detail mode: Percentage value (e.g., 3.25)
   Proxy options:
   - strong increase
   - moderate increase
   - minimal increase
   - no increase
   - decrease
   Missing data rule: Report the agreed percentage. If the agreement sets an amount instead, report it in the comment with the amount as a share of the median monthly wage, if that wage is known. If absent, leave empty.

4. Lump sum (`lump_sum`)
   Question: What is the estimated gross value in euro, for the median worker, of one-off payments that expire (e.g., a one-off bonus or profit sharing)? Recurring bonuses that are part of permanent pay belong to the pay increase. An envelope can be divided by the workforce.
   Detail mode: Gross amount in EUR
   Proxy options:
   - very high
   - high
   - moderate
   - low
   - none
   Missing data rule: Report exact figures converted to EUR if national currency is used. Report 0 only when the agreement provides no one-off payment; leave the value empty when the text does not cover it, with an explanatory note. Zero means a zero amount, not an unknown.

5. Multi-employer agreements (`multi_employer_agreements`)
   Question: How many collective wage agreements involve several employers or the entire sector?
   Detail mode: Integer count
   Proxy options:
   - many agreements / many employers
   - many agreements / few employers
   - few agreements / many employers
   - few agreements / few employers
   - no agreements
   Missing data rule: If scanning a single multi-employer agreement, record 1. If wider sectoral count is unknown from text, note scope limitations.

6. Single-employer agreements (`single_employer_agreements`)
   Question: How many collective wage agreements cover a single employer? If establishment agreements differ, count them separately.
   Detail mode: Integer count
   Proxy options:
   - very common
   - common
   - rare
   - very rare
   - none
   Missing data rule: If not reported in the agreement text, leave value empty and record "Not stated in agreement text".

7. Median monthly wage (`median_monthly_wage`)
   Question: What is the effective gross monthly pay level in euro of the median full-time worker in the sector?
   Detail mode: Gross monthly amount in EUR
   Proxy options:
   - very high
   - high
   - normal
   - low
   - very low
   Missing data rule: Agreement texts usually state minimum pay scales rather than effective pay. If the median wage is not explicitly given, leave the value empty and cite starting/scale rates in the comment.

8. Inflation rate (`inflation_rate`)
   Question: What is the annual change in prices (%), December to December (CPI or HICP)?
   Detail mode: Percentage value
   Proxy options:
   - strong inflation (+3%)
   - minor inflation (+1/+3%)
   - stable prices (+1/-1%)
   - minor deflation (-1/-3%)
   - strong deflation (-3%)
   Missing data rule: If the agreement mentions inflation assumptions or review thresholds without stating realized annual CPI, leave the value empty and note the stated thresholds in the comment.

9. Sectoral productivity (`sectoral_productivity`)
   Question: What is the annual change (%) in real gross value added per hour worked in the sector?
   Detail mode: Percentage value
   Proxy options:
   - strong growth
   - moderate growth
   - no growth
   - moderate decline
   - strong decline
   Missing data rule: If realized productivity growth is not published in the agreement, leave the value empty and note any conditional productivity clauses in the comment.

10. Outcome reporting (`outcome_reporting`)
   Question: Provide a short description of the general context and outcomes of collective bargaining for this year (e.g., framework agreements, non-wage bargaining such as training, remote work, health and safety, institutional review mechanisms).
   Format: Summary structured as Title and Content based exclusively on documented provisions.

### Annual results CSV schema

Column headers:
`organisation,sector,variable,year,value,comment,qual_value,row_mode`

Field specifications:
- `organisation`: Trade union or affiliate name.
- `sector`: Sector name: `Commerce`, `Banking`, `Insurances` or `ICT`.
- `variable`: Variable key.
- `year`: Four-digit year integer.
- `value`: Numeric detail value, or empty if missing / proxy mode.
- `comment`: Context or "Not stated in agreement text" when unstated.
- `qual_value`: Categorical proxy value, or empty if unassigned.
- `row_mode`: `num` for numeric detail, `qual` for proxy/qualitative mode, or empty for report.

## Module 2: Major agreements

This module records a representative range of collective agreements with a wage component (at most 10). Record each agreement under the year in which it was signed.

### Questionnaire and field definitions

For each agreement entry:

1. Reference (`company_name`)
   Question: Name of the employer(s), company, or sectoral branch covered by the agreement.
   Format: Text, maximum 200 characters.

2. Bargaining level (`level`)
   Question: At what collective bargaining level was the agreement negotiated?
   Allowed options:
   - entire sector
   - multi-employer
   - single-employer

3. Date of agreement (`date_of_agreement`)
   Question: What date was the agreement signed?
   Format: `DD-MM-YY` (e.g., 13-03-24).

4. Duration (`duration`)
   Question: What is the duration of the agreement in years?
   Format: Number of years (e.g., 1, 2 or 4; decimals allowed, such as 1.5).

5. Workers covered (`workers_affected`)
   Question: How many workers are covered by the collective agreement?
   Format: Integer count.
   Missing data rule: If total covered workers is not stated in the text, leave this field empty.

6. Pay increase (`wage_increase`)
   Question: What is the nominal increase (%) of wages and permanent benefits for the median worker, including indexation? For multi-year agreements, report the full increase and duration once.
   Format: Percentage number.

7. Lump sum (`lump_sum`)
   Question: What is the estimated gross value in euro, for the median worker, of one-off payments that expire?
   Format: Numeric amount in EUR; 0 when the agreement provides none, empty when unknown.

8. Other aspects (`other_changes`)
   Question: What exceptional or agenda-setting provisions does the same agreement contain (e.g., changes in working time)? Do not list separate routine agreements.
   Format: Text summary (maximum 100 words).

9. Comments (`comment`)
   Question: What additional observations or institutional notes apply?
   Format: Text summary (maximum 100 words).

### Major agreements CSV schema

Column headers:
`organisation,sector,year,row_idx,company_name,wage_increase,workers_affected,level,date_of_agreement,lump_sum,bargaining_climate,comment,duration,working_time_change,other_changes`

Field specifications:
- `organisation`: Trade union or affiliate name.
- `sector`: Sector name: `Commerce`, `Banking`, `Insurances` or `ICT`.
- `year`: Four-digit year integer.
- `row_idx`: Zero-based index (0 to 9).
- `company_name`: Employer or sectoral parties.
- `wage_increase`: Percentage number.
- `workers_affected`: Integer count, or empty if not stated in document.
- `level`: `entire sector`, `multi-employer`, or `single-employer`.
- `date_of_agreement`: Date in `DD-MM-YY` format.
- `lump_sum`: EUR amount; 0 when none, empty when unknown.
- `bargaining_climate`: Optional climate string.
- `comment`: Concise note.
- `duration`: Number of years (e.g., `2`).
- `working_time_change`: Optional working time details.
- `other_changes`: Non-wage provisions summary.

## Module 3: Major companies

This module tracks enterprise-level bargaining and representation across major employers.

### Questionnaire and field definitions

When analyzing a collective agreement PDF:
Collective agreements concluded at the sectoral or national multi-employer level typically do not contain company-level employment registries, individual firm union densities, or internal works council rosters.

Missing data rule:
If the source document does not contain company-level data, do not invent enterprise statistics. Explicitly note that company data is absent from the agreement document and leave the corresponding CSV fields empty.

### Major companies CSV schema

Column headers:
`organisation,sector,year,row_idx,company_name,agreement,workers,number_of_unions,union_members,ewc_presence,mnc,bargaining_climate,lump_sum,comment,union_density,worker_representation`

## Module 4: Ad hoc survey

This module captures institutional feedback from affiliates regarding the use of the platform.

### Questionnaire and field definitions

When analyzing a collective agreement PDF:
Survey evaluations represent user feedback and are not part of collective agreement texts.

Missing data rule:
Do not generate synthetic ratings or comments from an agreement text. Explicitly state that survey responses are not contained in the agreement text.

### Ad hoc survey CSV schema

Column headers:
`survey_id,user,organisation,country,sector,q1_rating,q2_rating,q3_rating,q4_text,hide_org,hide_sector,hide_country,hide_user,created_at,updated_at`
