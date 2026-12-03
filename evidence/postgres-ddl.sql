-- PostgreSQL 16 DDL（由 SQLAlchemy 元数据编译，工单 S2-TAX-003）

CREATE TABLE taxonomy_tag (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	site_id UUID NOT NULL, 
	code VARCHAR(64) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	definition TEXT, 
	parent_id UUID, 
	aliases JSONB, 
	version INTEGER NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	sort_no INTEGER NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by VARCHAR(64) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tag_org_code UNIQUE (org_id, code), 
	CONSTRAINT fk_tag_parent FOREIGN KEY(parent_id) REFERENCES taxonomy_tag (id) ON DELETE RESTRICT
);
CREATE INDEX ix_tag_org_status ON taxonomy_tag (org_id, status);
CREATE INDEX ix_tag_parent ON taxonomy_tag (org_id, parent_id);

CREATE TABLE taxonomy_tag_version (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	site_id UUID NOT NULL, 
	tag_id UUID NOT NULL, 
	version INTEGER NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	definition TEXT, 
	parent_id UUID, 
	aliases JSONB, 
	status VARCHAR(16) NOT NULL, 
	effective_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	actor VARCHAR(64) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by VARCHAR(64) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_tag_version_org_tag_version UNIQUE (org_id, tag_id, version), 
	CONSTRAINT fk_tag_version_tag FOREIGN KEY(tag_id) REFERENCES taxonomy_tag (id) ON DELETE CASCADE
);
CREATE INDEX ix_tag_version_lookup ON taxonomy_tag_version (org_id, tag_id, version);

CREATE TABLE taxonomy_tag_history (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	site_id UUID NOT NULL, 
	tag_id UUID NOT NULL, 
	version_from INTEGER NOT NULL, 
	version_to INTEGER NOT NULL, 
	action VARCHAR(32) NOT NULL, 
	before_name VARCHAR(128), 
	after_name VARCHAR(128), 
	before_definition TEXT, 
	after_definition TEXT, 
	before_parent_id UUID, 
	after_parent_id UUID, 
	before_aliases JSONB, 
	after_aliases JSONB, 
	changed_fields JSONB, 
	actor VARCHAR(64) NOT NULL, 
	operated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	note VARCHAR(200), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by VARCHAR(64) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	CONSTRAINT fk_tag_history_tag FOREIGN KEY(tag_id) REFERENCES taxonomy_tag (id) ON DELETE CASCADE
);
CREATE INDEX ix_tag_history_tag_at ON taxonomy_tag_history (org_id, tag_id, operated_at);
CREATE INDEX ix_tag_history_tag_version ON taxonomy_tag_history (org_id, tag_id, version_to);

CREATE TABLE audit_log (
	id UUID NOT NULL, 
	org_id UUID NOT NULL, 
	site_id UUID NOT NULL, 
	action VARCHAR(64) NOT NULL, 
	object_type VARCHAR(48) NOT NULL, 
	object_id UUID NOT NULL, 
	actor VARCHAR(64) NOT NULL, 
	payload JSONB, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_by VARCHAR(64) NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	deleted_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_audit_org_created ON audit_log (org_id, created_at);
CREATE INDEX ix_audit_org_object ON audit_log (org_id, object_type, object_id);
