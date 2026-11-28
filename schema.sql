
-- =====================================================
-- TODO APPLICATION DATABASE
-- Database: todo_app_db
-- Compatible with Flask + MySQL
-- =====================================================

-- Create database
CREATE DATABASE IF NOT EXISTS todo_app_db;

USE todo_app_db;


-- =====================================================
-- 1. USERS TABLE
-- Stores registered users and administrators
-- =====================================================

CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,

    username VARCHAR(100) NOT NULL,

    email VARCHAR(150) NOT NULL UNIQUE,

    password_hash VARCHAR(255) NOT NULL,

    role ENUM('user', 'admin') NOT NULL DEFAULT 'user',

    active TINYINT(1) NOT NULL DEFAULT 1,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);


-- =====================================================
-- 2. TASKS TABLE
-- Stores tasks belonging to individual users
-- =====================================================

CREATE TABLE IF NOT EXISTS tasks (
    id INT AUTO_INCREMENT PRIMARY KEY,

    user_id INT NOT NULL,

    title VARCHAR(255) NOT NULL,

    description TEXT,

    priority ENUM('low', 'medium', 'high')
        NOT NULL DEFAULT 'medium',

    due_date DATE,

    status ENUM('pending', 'in_progress', 'completed')
        NOT NULL DEFAULT 'pending',

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    -- Foreign key relationship
    CONSTRAINT fk_tasks_users
        FOREIGN KEY (user_id)
        REFERENCES users(id)
        ON DELETE CASCADE,

    -- Indexes for faster queries
    INDEX idx_tasks_user_id (user_id),

    INDEX idx_tasks_status (status),

    INDEX idx_tasks_priority (priority),

    INDEX idx_tasks_due_date (due_date)
);


-- =====================================================
-- DATABASE SETUP COMPLETED
-- =====================================================

-- Verify database and tables
SELECT DATABASE() AS current_database;

SHOW TABLES;

DESCRIBE users;

DESCRIBE tasks;
