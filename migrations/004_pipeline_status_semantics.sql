UPDATE pi_v2_pipeline_stage_runs
SET status = 'not_configured',
    last_message = 'Processor not configured; stage did not run',
    updated_at = now()
WHERE last_message = 'No deterministic processor configured for this stage';

UPDATE pi_v2_scan_runs s
SET status = 'completed_with_warnings',
    error_message = 'Evidence collection completed, but one or more requested downstream processors were not configured.',
    updated_at = now()
WHERE s.continue_pipeline = true
  AND s.status = 'completed'
  AND EXISTS (
      SELECT 1 FROM pi_v2_pipeline_stage_runs p
      WHERE p.scan_run_id = s.id AND p.status = 'not_configured'
  );
