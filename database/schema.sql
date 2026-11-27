-- MySQL schema for Amazon RDS (generated from models.py).
-- You normally don't need to run this: 'flask --app app init-db' creates the tables.
-- Kept here for the project report and for manual setup.
CREATE DATABASE IF NOT EXISTS disasterdb CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE disasterdb;

CREATE TABLE resources (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(160) NOT NULL, 
	category VARCHAR(40) NOT NULL, 
	quantity INTEGER NOT NULL, 
	unit VARCHAR(30), 
	min_quantity INTEGER NOT NULL, 
	location VARCHAR(160), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE shelters (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(160) NOT NULL, 
	address VARCHAR(255) NOT NULL, 
	latitude FLOAT, 
	longitude FLOAT, 
	capacity INTEGER NOT NULL, 
	occupancy INTEGER NOT NULL, 
	contact_phone VARCHAR(30), 
	facilities VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(120) NOT NULL, 
	email VARCHAR(160) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE volunteers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(120) NOT NULL, 
	phone VARCHAR(30) NOT NULL, 
	email VARCHAR(160), 
	skills VARCHAR(255), 
	area VARCHAR(160), 
	availability VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE help_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(120) NOT NULL, 
	phone VARCHAR(30) NOT NULL, 
	need_type VARCHAR(40) NOT NULL, 
	urgency VARCHAR(20) NOT NULL, 
	people_count INTEGER, 
	description TEXT, 
	latitude FLOAT, 
	longitude FLOAT, 
	location_text VARCHAR(255), 
	status VARCHAR(20) NOT NULL, 
	assigned_volunteer_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(assigned_volunteer_id) REFERENCES volunteers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE incidents (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	incident_type VARCHAR(40) NOT NULL, 
	severity VARCHAR(20) NOT NULL, 
	description TEXT NOT NULL, 
	latitude FLOAT NOT NULL, 
	longitude FLOAT NOT NULL, 
	location_text VARCHAR(255), 
	people_affected INTEGER, 
	image_key VARCHAR(255), 
	reporter_name VARCHAR(120), 
	reporter_phone VARCHAR(30), 
	priority_score INTEGER, 
	priority_label VARCHAR(30), 
	status VARCHAR(20) NOT NULL, 
	processed_by VARCHAR(20), 
	admin_notes TEXT, 
	assigned_volunteer_id INTEGER, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(assigned_volunteer_id) REFERENCES volunteers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
