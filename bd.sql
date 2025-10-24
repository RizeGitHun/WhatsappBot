-- Пользователи
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    user_id INTEGER UNIQUE,
    username TEXT,
    full_name TEXT,
    is_admin BOOLEAN DEFAULT FALSE,
    balance REAL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Номера от пользователей
CREATE TABLE phone_numbers (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    phone_number TEXT,
    status TEXT DEFAULT 'pending', -- pending, approved, active, rejected
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    start_time TIMESTAMP, -- время когда нажали "встал"
    end_time TIMESTAMP, -- время когда нажали "слет"
    duration_minutes REAL, -- продолжительность в минутах
    earnings REAL DEFAULT 0, -- заработок с этой заявки
    FOREIGN KEY (user_id) REFERENCES users (id)
);

-- Статистика
CREATE TABLE stats (
    id INTEGER PRIMARY KEY,
    date TEXT,
    total_numbers INTEGER DEFAULT 0,
    successful_numbers INTEGER DEFAULT 0,
    total_earnings REAL DEFAULT 0
);