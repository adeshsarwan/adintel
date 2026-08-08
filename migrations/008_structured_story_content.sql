ALTER TABLE pi_v2_stories
 ADD COLUMN IF NOT EXISTS generated_content JSONB NOT NULL DEFAULT '{}'::jsonb;
