CREATE TABLE IF NOT EXISTS pi_v2_story_publications (
 id BIGSERIAL PRIMARY KEY,
 story_id BIGINT NOT NULL REFERENCES pi_v2_stories(id) ON DELETE CASCADE,
 slug TEXT NOT NULL,
 canonical_url TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending'
  CHECK(status IN ('pending','rendered','committed','deploying','published','failed')),
 rendered_content_hash TEXT,
 git_commit_sha TEXT,
 deployment_status TEXT NOT NULL DEFAULT 'pending',
 verification_status TEXT NOT NULL DEFAULT 'pending',
 published_at TIMESTAMPTZ,
 last_verified_at TIMESTAMPTZ,
 error_message TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(story_id),
 UNIQUE(slug)
);

CREATE INDEX IF NOT EXISTS pi_v2_story_publications_status_idx
 ON pi_v2_story_publications(status,verification_status);
CREATE INDEX IF NOT EXISTS pi_v2_story_publications_published_idx
 ON pi_v2_story_publications(published_at DESC)
 WHERE status='published';
