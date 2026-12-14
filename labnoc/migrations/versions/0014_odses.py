"""Версионные снимки ODSES 4.1 с независимыми ключами поставок."""
from alembic import op

revision = "0014_odses"
down_revision = "0013_experiment_links"
branch_labels = None
depends_on = None

SCHEMA = """
CREATE TABLE odses_package (
    digest TEXT PRIMARY KEY NOT NULL,
    generated TEXT NOT NULL,
    payload BLOB NOT NULL
);

CREATE TABLE odses_schema_info (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    key TEXT NOT NULL,
    value TEXT,
    PRIMARY KEY(batch, key)
) WITHOUT ROWID;

CREATE TABLE odses_participant (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    full_name TEXT NOT NULL,
    org TEXT,
    position TEXT,
    contacts TEXT,
    id_status TEXT DEFAULT 'provisional' CHECK(id_status IN('provisional','verified_cca','verified_abn')),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_participant_alias (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    alias_uuid TEXT NOT NULL,
    participant_id TEXT NOT NULL,
    source_system TEXT,
    merged_on TEXT,
    merged_by TEXT,
    FOREIGN KEY(batch, participant_id) REFERENCES odses_participant(batch, id),
    FOREIGN KEY(batch, merged_by) REFERENCES odses_participant(batch, id),
    PRIMARY KEY(batch, alias_uuid)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_role (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    code TEXT NOT NULL,
    description TEXT,
    PRIMARY KEY(batch, code)
) WITHOUT ROWID;

CREATE TABLE odses_ontology (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    code TEXT NOT NULL,
    version TEXT NOT NULL,
    title TEXT,
    status TEXT,
    parent_ontology_id TEXT,
    UNIQUE(batch, code,version),
    FOREIGN KEY(batch, parent_ontology_id) REFERENCES odses_ontology(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_scale (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    title TEXT,
    unit TEXT,
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_scale_step (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    scale_id TEXT NOT NULL,
    ord INTEGER NOT NULL,
    label TEXT NOT NULL,
    lower REAL,
    upper REAL,
    lower_inclusive INTEGER,
    upper_inclusive INTEGER,
    UNIQUE(batch, scale_id,ord),
    FOREIGN KEY(batch, scale_id) REFERENCES odses_scale(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_ontology_term (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    ontology_id TEXT NOT NULL,
    parent_term_id TEXT,
    level_name TEXT,
    code TEXT,
    label_ru TEXT,
    label_status TEXT DEFAULT 'confirmed' CHECK(label_status IN('confirmed','unconfirmed','candidate')),
    alt_labels TEXT,
    value_type TEXT CHECK(value_type IN('category','number','interval','text','bool','quantity')),
    unit TEXT,
    scale_id TEXT,
    role_hint TEXT CHECK(role_hint IN('entity','env','response')),
    notes TEXT,
    FOREIGN KEY(batch, ontology_id) REFERENCES odses_ontology(batch, id),
    FOREIGN KEY(batch, parent_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, scale_id) REFERENCES odses_scale(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_method (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT,
    result_term_id TEXT,
    unit TEXT,
    standard_ref TEXT,
    equipment_class TEXT,
    FOREIGN KEY(batch, result_term_id) REFERENCES odses_ontology_term(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_method_set (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    ontology_id TEXT,
    title TEXT,
    FOREIGN KEY(batch, ontology_id) REFERENCES odses_ontology(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_method_set_item (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    method_set_id TEXT,
    term_id TEXT,
    method_id TEXT,
    required INTEGER DEFAULT 0,
    PRIMARY KEY(batch, method_set_id,term_id),
    FOREIGN KEY(batch, method_set_id) REFERENCES odses_method_set(batch, id),
    FOREIGN KEY(batch, term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, method_id) REFERENCES odses_method(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_term_value (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    term_id TEXT NOT NULL,
    resolution_level TEXT,
    value_num REAL,
    value_text TEXT,
    value_term_id TEXT,
    unit TEXT,
    range_lo REAL,
    range_hi REAL,
    range_lo_incl INTEGER,
    range_hi_incl INTEGER,
    uncertainty TEXT,
    FOREIGN KEY(batch, term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, value_term_id) REFERENCES odses_ontology_term(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_experiment (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    version_id INTEGER NOT NULL DEFAULT 1,
    previous_version_id INTEGER,
    kind TEXT NOT NULL CHECK(kind IN('research','composite','elementary')),
    parent_id TEXT,
    seq_no INTEGER,
    code TEXT,
    title TEXT NOT NULL,
    purpose TEXT,
    motivation TEXT,
    conditions_text TEXT,
    period_start TEXT,
    period_end TEXT,
    ontology_id TEXT,
    method_set_id TEXT,
    has_hypothesis INTEGER DEFAULT 0,
    is_exploratory INTEGER DEFAULT 1,
    status TEXT DEFAULT 'draft' CHECK(status IN('draft','planned','running','done','confirmed','rejected')),
    data_status TEXT DEFAULT 'no_data' CHECK(data_status IN('no_data','aggregated_only','primary_available')),
    source_note TEXT,
    created_at TEXT,
    created_by TEXT,
    change_reason TEXT,
    FOREIGN KEY(batch, parent_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, ontology_id) REFERENCES odses_ontology(batch, id),
    FOREIGN KEY(batch, method_set_id) REFERENCES odses_method_set(batch, id),
    FOREIGN KEY(batch, created_by) REFERENCES odses_participant(batch, id),
    PRIMARY KEY(batch, id),
    UNIQUE(batch, code)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_participant (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    experiment_id TEXT,
    role_code TEXT,
    participant_id TEXT,
    period_from TEXT,
    period_to TEXT,
    PRIMARY KEY(batch, experiment_id,role_code,participant_id),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, role_code) REFERENCES odses_experiment_role(batch, code),
    FOREIGN KEY(batch, participant_id) REFERENCES odses_participant(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_analysis_catalog (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    code TEXT,
    title TEXT NOT NULL,
    method_id TEXT,
    FOREIGN KEY(batch, method_id) REFERENCES odses_method(batch, id),
    PRIMARY KEY(batch, id),
    UNIQUE(batch, code)
) WITHOUT ROWID;

CREATE TABLE odses_analysis_performer (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    analysis_id TEXT,
    participant_id TEXT,
    PRIMARY KEY(batch, analysis_id,participant_id),
    FOREIGN KEY(batch, analysis_id) REFERENCES odses_analysis_catalog(batch, id),
    FOREIGN KEY(batch, participant_id) REFERENCES odses_participant(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_source_ref (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    kind TEXT CHECK(kind IN('literature','internet','report')),
    citation TEXT,
    url TEXT,
    accessed_on TEXT,
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_source (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    experiment_id TEXT,
    source_id TEXT,
    anchor TEXT,
    role TEXT,
    PRIMARY KEY(batch, experiment_id,source_id),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, source_id) REFERENCES odses_source_ref(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_link (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    from_id TEXT,
    to_id TEXT,
    relation TEXT CHECK(relation IN('based_on','continues','repeats','refutes','compared_with')),
    declared_by TEXT,
    comment TEXT,
    PRIMARY KEY(batch, from_id,to_id,relation),
    FOREIGN KEY(batch, from_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, to_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, declared_by) REFERENCES odses_participant(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_sampling_site (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    name TEXT,
    geometry TEXT,
    sampled_on TEXT,
    depth_from_cm REAL,
    depth_to_cm REAL,
    soil_type_term_id TEXT,
    land_use_term_id TEXT,
    notes TEXT,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, soil_type_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, land_use_term_id) REFERENCES odses_ontology_term(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_equipment (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    name TEXT,
    model TEXT,
    inventory_no TEXT,
    io_type TEXT CHECK(io_type IN('digital','analog','manual')),
    output_format TEXT,
    calibration_date TEXT,
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_equipment (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    experiment_id TEXT,
    equipment_id TEXT,
    settings TEXT,
    purpose TEXT,
    method_id TEXT,
    PRIMARY KEY(batch, experiment_id,equipment_id),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, equipment_id) REFERENCES odses_equipment(batch, id),
    FOREIGN KEY(batch, method_id) REFERENCES odses_method(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_factor (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    term_id TEXT,
    code TEXT,
    label_ru TEXT,
    ord INTEGER,
    kind TEXT CHECK(kind IN('treatment','blocking','covariate','nuisance')),
    dof_kind TEXT CHECK(dof_kind IN('manipulated','natural','blocking','covariate')),
    levels_kind TEXT CHECK(levels_kind IN('discrete','interval','multiple_of_background')),
    levels_count INTEGER,
    stat_df INTEGER,
    intent_response_term_id TEXT,
    intent_direction TEXT CHECK(intent_direction IN('increase','decrease','stabilize','explore')),
    intent_target_lo REAL,
    intent_target_hi REAL,
    intent_unit TEXT,
    intent_rationale TEXT,
    is_exploratory INTEGER DEFAULT 1,
    UNIQUE(batch, experiment_id,code),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, intent_response_term_id) REFERENCES odses_ontology_term(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_factor_relation (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    factor_a TEXT,
    factor_b TEXT,
    relation TEXT CHECK(relation IN('crossed','nested_in','confounded_with','aliased','depends_on')),
    comment TEXT,
    PRIMARY KEY(batch, factor_a,factor_b,relation),
    FOREIGN KEY(batch, factor_a) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, factor_b) REFERENCES odses_factor(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_factor_level (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    factor_id TEXT NOT NULL,
    ord INTEGER,
    code TEXT,
    label_ru TEXT,
    term_id TEXT,
    value_num REAL,
    value_unit TEXT,
    dose_basis TEXT CHECK(dose_basis IN('absolute','percent_mass','multiple_of_background')),
    is_control INTEGER DEFAULT 0,
    parent_level_id TEXT,
    source_label TEXT,
    UNIQUE(batch, factor_id,code),
    FOREIGN KEY(batch, factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, parent_level_id) REFERENCES odses_factor_level(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_level_component (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    level_id TEXT,
    order_no INTEGER,
    component_term_id TEXT,
    component_role TEXT CHECK(component_role IN('base','amendment','carrier','oxidant','chelator','plant')),
    dose_value REAL,
    dose_unit TEXT,
    dose_basis TEXT,
    PRIMARY KEY(batch, level_id,order_no),
    FOREIGN KEY(batch, level_id) REFERENCES odses_factor_level(batch, id),
    FOREIGN KEY(batch, component_term_id) REFERENCES odses_ontology_term(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_design_cell (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    code TEXT NOT NULL,
    variant_no INTEGER,
    is_control INTEGER DEFAULT 0,
    source_label TEXT,
    status TEXT DEFAULT 'planned' CHECK(status IN('planned','realized','missing')),
    UNIQUE(batch, experiment_id,code),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    PRIMARY KEY(batch, id),
    UNIQUE(batch, id, experiment_id)
) WITHOUT ROWID;

CREATE TABLE odses_design_cell_level (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    design_cell_id TEXT,
    factor_id TEXT,
    level_id TEXT NOT NULL,
    PRIMARY KEY(batch, design_cell_id,factor_id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, level_id) REFERENCES odses_factor_level(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_plot (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    design_cell_id TEXT NOT NULL,
    plot_replicate_no INTEGER,
    plot_code TEXT,
    area_m2 REAL,
    geometry TEXT,
    replicate_basis TEXT DEFAULT 'confirmed' CHECK(replicate_basis IN('confirmed','assumed_plot')),
    UNIQUE(batch, design_cell_id,plot_replicate_no),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    PRIMARY KEY(batch, id),
    FOREIGN KEY(batch, design_cell_id, experiment_id) REFERENCES odses_design_cell(batch, id, experiment_id),
    UNIQUE(batch, id, design_cell_id)
) WITHOUT ROWID;

CREATE TABLE odses_sample (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    plot_id TEXT NOT NULL,
    collected_on TEXT,
    depth_from_cm REAL,
    depth_to_cm REAL,
    container_code TEXT,
    treatment_log TEXT,
    FOREIGN KEY(batch, plot_id) REFERENCES odses_plot(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_experiment_condition (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    scope TEXT NOT NULL CHECK(scope IN('experiment','design_cell','plot','sample','measurement')),
    design_cell_id TEXT,
    plot_id TEXT,
    sample_id TEXT,
    term_id TEXT NOT NULL,
    term_value_id TEXT,
    unit TEXT,
    control_mode TEXT NOT NULL CHECK(control_mode IN('fixed','varied','observed','uncontrolled','unknown')),
    factor_id TEXT,
    phase TEXT CHECK(phase IN('preparation','exposure','measurement')),
    start_at TEXT,
    end_at TEXT,
    method_id TEXT,
    source_kind TEXT CHECK(source_kind IN('set','measured','taken_from_literature','assumed')),
    planned_condition_id TEXT,
    gap_reason TEXT,
    CHECK(control_mode<>'varied' OR factor_id IS NOT NULL),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, plot_id) REFERENCES odses_plot(batch, id),
    FOREIGN KEY(batch, sample_id) REFERENCES odses_sample(batch, id),
    FOREIGN KEY(batch, term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, term_value_id) REFERENCES odses_term_value(batch, id),
    FOREIGN KEY(batch, factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, method_id) REFERENCES odses_method(batch, id),
    FOREIGN KEY(batch, planned_condition_id) REFERENCES odses_experiment_condition(batch, id),
    PRIMARY KEY(batch, id),
    CHECK((scope='design_cell')=(design_cell_id IS NOT NULL) AND (scope='plot')=(plot_id IS NOT NULL) AND (scope='sample')=(sample_id IS NOT NULL))
) WITHOUT ROWID;

CREATE TABLE odses_environment_profile (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    design_cell_id TEXT,
    fixed_hash TEXT,
    completeness REAL,
    uncontrolled_count INTEGER,
    unknown_count INTEGER,
    reproducibility_class TEXT CHECK(reproducibility_class IN('A','B','C')),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, design_cell_id, experiment_id) REFERENCES odses_design_cell(batch, id, experiment_id),
    UNIQUE(batch, id, design_cell_id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_environment_profile_condition (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    profile_id TEXT,
    condition_id TEXT,
    PRIMARY KEY(batch, profile_id,condition_id),
    FOREIGN KEY(batch, profile_id) REFERENCES odses_environment_profile(batch, id),
    FOREIGN KEY(batch, condition_id) REFERENCES odses_experiment_condition(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_data_file (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    format TEXT,
    path TEXT,
    checksum_sha256 TEXT,
    kind TEXT CHECK(kind IN('primary','intake','export')),
    sheet_map TEXT,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_measurement (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    response_term_id TEXT NOT NULL,
    method_id TEXT,
    equipment_id TEXT,
    parallel_no INTEGER,
    value REAL,
    unit TEXT,
    measured_on TEXT,
    data_file_id TEXT,
    cell_ref TEXT,
    FOREIGN KEY(batch, sample_id) REFERENCES odses_sample(batch, id),
    FOREIGN KEY(batch, response_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, method_id) REFERENCES odses_method(batch, id),
    FOREIGN KEY(batch, equipment_id) REFERENCES odses_equipment(batch, id),
    FOREIGN KEY(batch, data_file_id) REFERENCES odses_data_file(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_measurement_condition (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    measurement_id TEXT,
    condition_id TEXT,
    PRIMARY KEY(batch, measurement_id,condition_id),
    FOREIGN KEY(batch, measurement_id) REFERENCES odses_measurement(batch, id),
    FOREIGN KEY(batch, condition_id) REFERENCES odses_experiment_condition(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_observation (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    design_cell_id TEXT NOT NULL,
    plot_id TEXT,
    environment_profile_id TEXT,
    response_term_id TEXT NOT NULL,
    value REAL,
    unit TEXT,
    value_kind TEXT CHECK(value_kind IN('raw','mean_parallel','mean_plot','normalized_to_control','derived')),
    aggregation_level TEXT CHECK(aggregation_level IN('parallel','plot','unknown')) DEFAULT 'unknown',
    n_parallel INTEGER,
    n_plots INTEGER,
    sd REAL,
    se REAL,
    control_ref_id TEXT,
    derived_formula TEXT,
    data_file_id TEXT,
    cell_ref TEXT,
    needs_review INTEGER DEFAULT 0,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, plot_id) REFERENCES odses_plot(batch, id),
    FOREIGN KEY(batch, environment_profile_id) REFERENCES odses_environment_profile(batch, id),
    FOREIGN KEY(batch, response_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, control_ref_id) REFERENCES odses_observation(batch, id),
    FOREIGN KEY(batch, data_file_id) REFERENCES odses_data_file(batch, id),
    PRIMARY KEY(batch, id),
    FOREIGN KEY(batch, design_cell_id, experiment_id) REFERENCES odses_design_cell(batch, id, experiment_id),
    FOREIGN KEY(batch, environment_profile_id, design_cell_id) REFERENCES odses_environment_profile(batch, id, design_cell_id),
    FOREIGN KEY(batch, plot_id, design_cell_id) REFERENCES odses_plot(batch, id, design_cell_id)
) WITHOUT ROWID;

CREATE TABLE odses_observation_source (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    observation_id TEXT,
    source_observation_id TEXT,
    PRIMARY KEY(batch, observation_id,source_observation_id),
    FOREIGN KEY(batch, observation_id) REFERENCES odses_observation(batch, id),
    FOREIGN KEY(batch, source_observation_id) REFERENCES odses_observation(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_attainment (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    factor_id TEXT,
    level_id TEXT,
    design_cell_id TEXT,
    environment_profile_id TEXT,
    response_term_id TEXT,
    status TEXT NOT NULL CHECK(status IN('achieved','not_achieved','opposite','undetermined')),
    effect_value REAL,
    effect_unit TEXT,
    effect_kind TEXT CHECK(effect_kind IN('diff','pct_of_control','ratio','class','slope')),
    scale_step_id TEXT,
    effective_lo REAL,
    effective_hi REAL,
    conditions_snapshot TEXT,
    do_not_repeat_if TEXT,
    reason TEXT,
    formula TEXT,
    needs_review INTEGER DEFAULT 0,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, level_id) REFERENCES odses_factor_level(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, environment_profile_id) REFERENCES odses_environment_profile(batch, id),
    FOREIGN KEY(batch, response_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, scale_step_id) REFERENCES odses_scale_step(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_attainment_factor (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    attainment_id TEXT,
    factor_id TEXT,
    level_id TEXT,
    PRIMARY KEY(batch, attainment_id,factor_id),
    FOREIGN KEY(batch, attainment_id) REFERENCES odses_attainment(batch, id),
    FOREIGN KEY(batch, factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, level_id) REFERENCES odses_factor_level(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_attainment_observation (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    attainment_id TEXT,
    observation_id TEXT,
    role TEXT CHECK(role IN('subject','control')),
    PRIMARY KEY(batch, attainment_id,observation_id),
    FOREIGN KEY(batch, attainment_id) REFERENCES odses_attainment(batch, id),
    FOREIGN KEY(batch, observation_id) REFERENCES odses_observation(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_derived_result (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    kind TEXT CHECK(kind IN('threshold','index','mean_over_levels')),
    design_cell_id TEXT,
    subject_label TEXT,
    soil_term_id TEXT,
    response_term_id TEXT,
    scale_step_id TEXT,
    value REAL,
    class_label TEXT,
    lower REAL,
    upper REAL,
    lower_inclusive INTEGER,
    upper_inclusive INTEGER,
    unit TEXT,
    background_value REAL,
    is_key_class INTEGER DEFAULT 0,
    attainment_id TEXT,
    formula TEXT,
    data_file_id TEXT,
    cell_ref TEXT,
    needs_review INTEGER DEFAULT 0,
    review_note TEXT,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, design_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, soil_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, response_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, scale_step_id) REFERENCES odses_scale_step(batch, id),
    FOREIGN KEY(batch, attainment_id) REFERENCES odses_attainment(batch, id),
    FOREIGN KEY(batch, data_file_id) REFERENCES odses_data_file(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_derived_result_source (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    derived_result_id TEXT,
    observation_id TEXT,
    PRIMARY KEY(batch, derived_result_id,observation_id),
    FOREIGN KEY(batch, derived_result_id) REFERENCES odses_derived_result(batch, id),
    FOREIGN KEY(batch, observation_id) REFERENCES odses_observation(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis_group (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    question TEXT,
    relation TEXT CHECK(relation IN('exclusive','non_exclusive')),
    resolution TEXT CHECK(resolution IN('exactly_one_or_inconclusive','any')),
    alpha_adjust TEXT CHECK(alpha_adjust IN('none','bonferroni','holm')),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    group_id TEXT,
    code TEXT,
    kind TEXT CHECK(kind IN('main','alternative','null')),
    alternative_of TEXT,
    statement TEXT NOT NULL,
    rationale TEXT,
    expected_direction TEXT,
    on_unknown TEXT DEFAULT 'inconclusive' CHECK(on_unknown IN('inconclusive','rejected')),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    FOREIGN KEY(batch, group_id) REFERENCES odses_hypothesis_group(batch, id),
    FOREIGN KEY(batch, alternative_of) REFERENCES odses_hypothesis(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_predicate_node (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    hypothesis_id TEXT NOT NULL,
    parent_id TEXT,
    ord INTEGER,
    node_type TEXT NOT NULL CHECK(node_type IN('AND','OR','NOT','FORALL','EXISTS','LEAF','REF')),
    quantifier_factor_id TEXT,
    quantifier_levels TEXT,
    response_term_id TEXT,
    subject_level_id TEXT,
    subject_cell_id TEXT,
    reference_level_id TEXT,
    metric TEXT CHECK(metric IN('raw','pct_of_control','diff','ratio','slope')),
    aggregate TEXT CHECK(aggregate IN('mean_plots','median','each_plot')),
    comparator TEXT,
    threshold_lo REAL,
    threshold_hi REAL,
    unit TEXT,
    stat_test TEXT,
    alpha REAL,
    min_effect REAL,
    min_n INTEGER,
    ref_hypothesis_id TEXT,
    FOREIGN KEY(batch, hypothesis_id) REFERENCES odses_hypothesis(batch, id),
    FOREIGN KEY(batch, parent_id) REFERENCES odses_predicate_node(batch, id),
    FOREIGN KEY(batch, quantifier_factor_id) REFERENCES odses_factor(batch, id),
    FOREIGN KEY(batch, response_term_id) REFERENCES odses_ontology_term(batch, id),
    FOREIGN KEY(batch, subject_level_id) REFERENCES odses_factor_level(batch, id),
    FOREIGN KEY(batch, subject_cell_id) REFERENCES odses_design_cell(batch, id),
    FOREIGN KEY(batch, reference_level_id) REFERENCES odses_factor_level(batch, id),
    FOREIGN KEY(batch, ref_hypothesis_id) REFERENCES odses_hypothesis(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis_applicability (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    hypothesis_id TEXT,
    condition_id TEXT,
    PRIMARY KEY(batch, hypothesis_id,condition_id),
    FOREIGN KEY(batch, hypothesis_id) REFERENCES odses_hypothesis(batch, id),
    FOREIGN KEY(batch, condition_id) REFERENCES odses_experiment_condition(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis_evaluation (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    node_id TEXT,
    observed_value REAL,
    stat_value REAL,
    p_value REAL,
    truth TEXT CHECK(truth IN('T','F','U')),
    attainment_id TEXT,
    FOREIGN KEY(batch, node_id) REFERENCES odses_predicate_node(batch, id),
    FOREIGN KEY(batch, attainment_id) REFERENCES odses_attainment(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis_outcome (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    hypothesis_id TEXT,
    verdict TEXT CHECK(verdict IN('confirmed','rejected','inconclusive','not_applicable')),
    winning_hypothesis_id TEXT,
    failed_node_id TEXT,
    attainment_id TEXT,
    conditions_snapshot TEXT,
    do_not_repeat_if TEXT,
    reproducibility_note TEXT,
    created_at TEXT,
    FOREIGN KEY(batch, hypothesis_id) REFERENCES odses_hypothesis(batch, id),
    FOREIGN KEY(batch, winning_hypothesis_id) REFERENCES odses_hypothesis(batch, id),
    FOREIGN KEY(batch, failed_node_id) REFERENCES odses_predicate_node(batch, id),
    FOREIGN KEY(batch, attainment_id) REFERENCES odses_attainment(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_hypothesis_edge (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    from_id TEXT,
    to_id TEXT,
    edge_type TEXT CHECK(edge_type IN('requires','refines','branches_to','excludes','supersedes')),
    branch_label TEXT,
    PRIMARY KEY(batch, from_id,to_id,edge_type),
    FOREIGN KEY(batch, from_id) REFERENCES odses_hypothesis(batch, id),
    FOREIGN KEY(batch, to_id) REFERENCES odses_hypothesis(batch, id)
) WITHOUT ROWID;

CREATE TABLE odses_review_question (
    batch TEXT NOT NULL REFERENCES odses_package(digest),
    id TEXT NOT NULL,
    experiment_id TEXT,
    entity_table TEXT,
    entity_id TEXT,
    question TEXT NOT NULL,
    addressee_role TEXT,
    status TEXT DEFAULT 'open' CHECK(status IN('open','answered','dropped')),
    answer TEXT,
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id),
    PRIMARY KEY(batch, id)
) WITHOUT ROWID;

CREATE INDEX ix_odses_cell_exp ON odses_design_cell(batch, experiment_id);

CREATE INDEX ix_odses_obs_cell ON odses_observation(batch, design_cell_id,response_term_id);

CREATE INDEX ix_odses_cond_exp ON odses_experiment_condition(batch, experiment_id,term_id);

CREATE INDEX ix_odses_term_parent ON odses_ontology_term(batch, parent_term_id);

CREATE INDEX ix_odses_profile_hash ON odses_environment_profile(batch, fixed_hash);

CREATE VIEW odses_archive_link AS
SELECT o.batch, o.id AS observation_id, a.revision, a.sheet, a.cell
FROM odses_observation o
JOIN odses_data_file d ON d.batch=o.batch AND d.id=o.data_file_id
JOIN revision r ON r.book=d.checksum_sha256
JOIN observation a ON a.revision=r.id AND o.cell_ref=a.sheet || '!' || a.cell;

CREATE TABLE odses_identity (
    batch TEXT NOT NULL,
    experiment_id TEXT NOT NULL,
    uuid TEXT NOT NULL,
    PRIMARY KEY(batch, experiment_id),
    UNIQUE(batch, uuid),
    FOREIGN KEY(batch, experiment_id) REFERENCES odses_experiment(batch, id)
) WITHOUT ROWID;
"""


def upgrade():
    for statement in SCHEMA.strip().split(";"):
        if statement.strip():
            op.get_bind().exec_driver_sql(statement.strip())


def downgrade():
    raise RuntimeError("Архив содержит редакции ODSES.")
