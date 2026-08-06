-- Guard values that would make lifecycle or progress reporting nonsensical.
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='pi_v2_landing_missing_nonnegative') THEN
  ALTER TABLE pi_v2_landing_pages ADD CONSTRAINT pi_v2_landing_missing_nonnegative CHECK(missing_consecutive_scans >= 0);
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='pi_v2_creative_missing_nonnegative') THEN
  ALTER TABLE pi_v2_creatives ADD CONSTRAINT pi_v2_creative_missing_nonnegative CHECK(missing_consecutive_scans >= 0);
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname='pi_v2_stage_progress_valid') THEN
  ALTER TABLE pi_v2_pipeline_stage_runs ADD CONSTRAINT pi_v2_stage_progress_valid CHECK(items_total >= 0 AND items_completed >= 0 AND items_failed >= 0 AND items_warning >= 0);
 END IF;
END $$;
