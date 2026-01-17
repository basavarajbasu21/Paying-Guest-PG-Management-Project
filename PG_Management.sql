-- Create database
CREATE DATABASE [PG_Management];
GO USE [PG_Management];
GO -- Create pg_list table
    CREATE TABLE pg_list (
        pg_id INT IDENTITY(1, 1) PRIMARY KEY,
        owner_mobile VARCHAR(15) NOT NULL UNIQUE,
        owner_name VARCHAR(100) NOT NULL,
        pg_name VARCHAR(100) NOT NULL,
        address VARCHAR(200) NOT NULL,
        manager_mobile VARCHAR(15) NOT NULL,
        manager_name VARCHAR(100) NOT NULL,
        manager_email VARCHAR(100) NOT NULL,
        pg_for VARCHAR(20) NOT NULL,
        accommodation_type VARCHAR(20) NOT NULL,
        sharing_prices NVARCHAR(MAX) NOT NULL,
        advance_amount FLOAT NOT NULL,
        security_amount FLOAT NOT NULL,
        no_of_floors INT NOT NULL,
        pg_images VARCHAR(200) NULL,
        password VARCHAR(128) NOT NULL
    );
GO -- ===== Add new address fields =====
ALTER TABLE pg_list
ADD created_at DATETIME DEFAULT GETDATE(),
    updated_at DATETIME DEFAULT GETDATE();
ALTER TABLE pg_list
ADD town_city VARCHAR(100) NOT NULL DEFAULT(''),
    pincode VARCHAR(10) NOT NULL DEFAULT(''),
    district VARCHAR(100) NOT NULL DEFAULT(''),
    state VARCHAR(100) NOT NULL DEFAULT(''),
    google_map_link VARCHAR(255) NULL;
-- ===== Add KYC document fields =====
ALTER TABLE pg_list
ADD owner_pan_path VARCHAR(200) NULL,
    owner_aadhar_path VARCHAR(200) NULL;
-- ===== Add separate PG image fields =====
ALTER TABLE pg_list
ADD pg_logo_path VARCHAR(200) NULL,
    pg_banner_path VARCHAR(200) NULL,
    pg_images_folder VARCHAR(200) NULL;
-- ===== Add Active/Inactive status =====
ALTER TABLE pg_list
ADD is_active BIT NOT NULL DEFAULT(1);
-- ===== If you want to update existing rows to active by default =====
UPDATE pg_list
SET is_active = 1
WHERE is_active IS NULL;
GO
ALTER TABLE pg_list
ADD document_type VARCHAR(20) NULL;
GO
ALTER TABLE pg_list
ADD owner_passport_path VARCHAR(200) NULL,
    owner_other_doc_path VARCHAR(200) NULL;
GO
ALTER TABLE pg_list
ADD document_type VARCHAR(20) NULL;
GO -- Create pg_rooms table
    CREATE TABLE pg_rooms (
        room_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        floor_no INT NOT NULL,
        room_no VARCHAR(10) NOT NULL,
        sharing_type VARCHAR(20) NOT NULL,
        total_beds INT NOT NULL,
        available_beds INT NOT NULL,
        CONSTRAINT FK_pg_rooms_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE
    );
GO -- Create beds table
    CREATE TABLE beds (
        bed_id INT IDENTITY(1, 1) PRIMARY KEY,
        room_id INT NOT NULL,
        bed_number INT NOT NULL,
        CONSTRAINT FK_beds_pg_rooms FOREIGN KEY (room_id) REFERENCES pg_rooms(room_id) ON DELETE CASCADE
    );
GO CREATE TABLE residents (
        resident_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        bed_id INT NULL,
        name VARCHAR(100) NOT NULL,
        contact_no VARCHAR(15) NOT NULL,
        email VARCHAR(100) NULL,
        dob DATE NULL,
        gender VARCHAR(10) NULL,
        document_path VARCHAR(200) NULL,
        emergency_contact VARCHAR(15) NULL,
        date_of_join DATE NULL,
        stay_type VARCHAR(20) NULL,
        accommodation_type VARCHAR(20) NULL,
        rent_amount FLOAT NULL,
        advance_paid FLOAT NULL,
        security_paid FLOAT NULL,
        notice_period_days INT NULL,
        next_rent_due_date DATE NULL,
        is_rent_paid_this_month BIT NOT NULL DEFAULT 0,
        -- 0 = No, 1 = Yes
        CONSTRAINT FK_residents_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE,
        CONSTRAINT FK_residents_beds FOREIGN KEY (bed_id) REFERENCES beds(bed_id)
    );
GO
ALTER TABLE residents
ADD photo_path VARCHAR(200) NULL;
ALTER TABLE residents
ADD document_type VARCHAR(50) NULL;
ALTER TABLE residents
ADD permanent_address VARCHAR(200) NULL;
ALTER TABLE residents
ADD town_city VARCHAR(100) NULL;
ALTER TABLE residents
ADD pincode VARCHAR(10) NULL;
ALTER TABLE residents
ADD district VARCHAR(100) NULL;
ALTER TABLE residents
ADD state VARCHAR(100) NULL;
-- Add leaving_date to residents table
ALTER TABLE residents
ADD leaving_date DATE NULL;
UPDATE Residents
SET photo_path = REPLACE(photo_path, 'static/', '')
WHERE photo_path LIKE 'static/%';
UPDATE Residents
SET photo_path = REPLACE(photo_path, '\\', '/')
WHERE photo_path LIKE '%\\%';
UPDATE PastResidents
SET photo_path = REPLACE(photo_path, 'static/', '')
WHERE photo_path LIKE 'static/%';
UPDATE PastResidents
SET photo_path = REPLACE(photo_path, '\\', '/')
WHERE photo_path LIKE '%\\%';
-- Create past_residents table
CREATE TABLE past_residents (
    past_resident_id INT IDENTITY(1, 1) PRIMARY KEY,
    pg_id INT NOT NULL,
    resident_id INT NOT NULL,
    name VARCHAR(100) NOT NULL,
    contact_no VARCHAR(15) NOT NULL,
    email VARCHAR(100) NULL,
    dob DATE NULL,
    gender VARCHAR(10) NULL,
    photo_path VARCHAR(200) NULL,
    document_type VARCHAR(50) NULL,
    document_path VARCHAR(200) NULL,
    emergency_contact VARCHAR(15) NULL,
    date_of_join DATE NULL,
    leaving_date DATE NULL,
    stay_type VARCHAR(20) NULL,
    accommodation_type VARCHAR(20) NULL,
    rent_amount FLOAT NULL,
    advance_paid FLOAT NULL,
    security_paid FLOAT NULL,
    notice_period_days INT NULL,
    next_rent_due_date DATE NULL,
    is_rent_paid_this_month BIT NOT NULL DEFAULT 0,
    permanent_address VARCHAR(200) NULL,
    town_city VARCHAR(100) NULL,
    pincode VARCHAR(10) NULL,
    district VARCHAR(100) NULL,
    state VARCHAR(100) NULL,
    floor_no INT NULL,
    room_no VARCHAR(10) NULL,
    bed_number INT NULL,
    sharing_type VARCHAR(20) NULL,
    total_paid FLOAT NULL,
    CONSTRAINT FK_past_residents_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE
);
ALTER TABLE past_residents
ADD advance_refunded FLOAT DEFAULT 0;
ALTER TABLE past_residents
ADD refund_method NVARCHAR(50) NULL;
-- Create payments table
CREATE TABLE payments (
    payment_id INT IDENTITY(1, 1) PRIMARY KEY,
    pg_id INT NOT NULL,
    resident_id INT NOT NULL,
    amount FLOAT NOT NULL,
    payment_date VARCHAR(10) NOT NULL,
    -- Consider using DATE or DATETIME if applicable
    payment_type VARCHAR(50) NOT NULL,
    payment_status VARCHAR(20) NOT NULL DEFAULT 'Pending',
    CONSTRAINT FK_payments_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE,
    CONSTRAINT FK_payments_residents FOREIGN KEY (resident_id) REFERENCES residents(resident_id) ON DELETE NO ACTION
);
GO
ALTER TABLE payments
ADD payment_method VARCHAR(50) NULL;
ALTER TABLE payments
ADD payment_for_month DATE NULL;
ALTER TABLE payments
ALTER COLUMN payment_date DATE NOT NULL;
ALTER TABLE payments
ADD transaction_id VARCHAR(100) NULL,
    remarks VARCHAR(255) NULL;
SELECT *
FROM information_schema.tables
WHERE table_name = 'past_payments';
DROP TABLE past_payments;
GO CREATE TABLE past_payments (
        payment_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        resident_id INT NOT NULL,
        amount DECIMAL(10, 2) NOT NULL,
        payment_date DATE NOT NULL,
        payment_type VARCHAR(50) NOT NULL,
        payment_mode VARCHAR(50),
        payment_status VARCHAR(20) NOT NULL,
        transaction_id VARCHAR(100),
        remarks VARCHAR(255)
    );
GO EXEC sp_rename 'past_payments.payment_mode',
    'payment_method',
    'COLUMN';
CREATE TABLE expense_categories (
    category_id INT IDENTITY(1, 1) PRIMARY KEY,
    pg_id INT NOT NULL,
    owner_mobile VARCHAR(15) NOT NULL,
    name VARCHAR(50) NOT NULL,
    created_at DATETIME DEFAULT GETDATE(),
    CONSTRAINT FK_expense_categories_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE
);
GO CREATE TABLE expenses (
        expense_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        owner_mobile VARCHAR(15) NOT NULL,
        category_id INT NULL,
        -- link to expense_categories
        amount FLOAT NOT NULL,
        date DATE NOT NULL DEFAULT (GETDATE()),
        description VARCHAR(255) NULL,
        created_at DATETIME DEFAULT GETDATE(),
        CONSTRAINT FK_expenses_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE,
        CONSTRAINT FK_expenses_category FOREIGN KEY (category_id) REFERENCES expense_categories(category_id) ON DELETE
        SET NULL
    );
GO
ALTER TABLE expenses
ADD receipt_path NVARCHAR(255) NULL;
ALTER TABLE expenses
ADD payment_method VARCHAR(50) NULL;
ALTER TABLE expenses
ADD reference_no VARCHAR(100) NULL;
ALTER TABLE expenses
ADD owner_mobile VARCHAR(15) NOT NULL;
ALTER TABLE expenses
ADD CONSTRAINT FK_expenses_owner_mobile FOREIGN KEY (owner_mobile) REFERENCES pg_list(owner_mobile);
-- Create announcements table
CREATE TABLE announcements (
    announcement_id INT IDENTITY(1, 1) PRIMARY KEY,
    pg_id INT NOT NULL,
    title VARCHAR(100) NOT NULL,
    description VARCHAR(500) NOT NULL,
    date_posted VARCHAR(10) NOT NULL,
    CONSTRAINT FK_announcements_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE
);
GO -- Create complaints table
    CREATE TABLE complaints (
        complaint_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        resident_id INT NOT NULL,
        description VARCHAR(500) NOT NULL,
        date_raised VARCHAR(10) NOT NULL,
        status VARCHAR(20) NOT NULL,
        -- Keep cascade only from pg_list
        CONSTRAINT FK_complaints_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE,
        CONSTRAINT FK_complaints_residents FOREIGN KEY (resident_id) REFERENCES residents(resident_id) ON DELETE NO ACTION
    );
GO -- Create updated meal_menu table
    CREATE TABLE meal_menu (
        menu_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        menu_type VARCHAR(20) NOT NULL,
        -- regular, special
        day VARCHAR(20) NULL,
        -- For regular menus (e.g., Monday, Tuesday)
        specific_date DATE NULL,
        -- For special menus
        occasion VARCHAR(100) NULL,
        -- For special menus (e.g., Diwali, Christmas)
        meal_type VARCHAR(20) NOT NULL,
        -- Veg, Non-Veg, Both
        breakfast_veg VARCHAR(200) NULL,
        breakfast_nonveg VARCHAR(200) NULL,
        lunch_veg VARCHAR(200) NULL,
        lunch_nonveg VARCHAR(200) NULL,
        dinner_veg VARCHAR(200) NULL,
        dinner_nonveg VARCHAR(200) NULL,
        sweets VARCHAR(200) NULL,
        -- For special menus
        CONSTRAINT FK_meal_menu_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE,
        CONSTRAINT CHK_menu_type CHECK (menu_type IN ('regular', 'special')),
        CONSTRAINT CHK_meal_type CHECK (meal_type IN ('Veg', 'Non-Veg', 'Both'))
    );
GO -- Create owner_financials table
    CREATE TABLE owner_financials (
        financial_id INT IDENTITY(1, 1) PRIMARY KEY,
        pg_id INT NOT NULL,
        month VARCHAR(7) NOT NULL,
        total_revenue FLOAT NOT NULL,
        total_expenses FLOAT NOT NULL,
        net_profit FLOAT NOT NULL,
        CONSTRAINT FK_owner_financials_pg_list FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id) ON DELETE CASCADE
    );
GO



-- ==============================================
-- Company-side staff (CEO / Manager / Employee)
-- ==============================================
CREATE TABLE staff_users (
    id INT IDENTITY(1,1) PRIMARY KEY,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL UNIQUE,
    mobile VARCHAR(15) NOT NULL UNIQUE,
    role VARCHAR(20) NOT NULL,              -- 'CEO', 'MANAGER', 'EMPLOYEE'
    password_hash VARCHAR(255) NOT NULL,
    is_active BIT NOT NULL DEFAULT(1),
    base_salary FLOAT NULL,
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    updated_at DATETIME NOT NULL DEFAULT(GETDATE())
);
GO

-- ==============================================
-- Company-wide transactions (non-PG specific)
-- ==============================================
CREATE TABLE company_transactions (
    id INT IDENTITY(1,1) PRIMARY KEY,
    tx_type VARCHAR(10) NOT NULL,           -- 'INCOME' or 'EXPENSE'
    category VARCHAR(100) NOT NULL,
    amount FLOAT NOT NULL,
    tx_date DATE NOT NULL DEFAULT(GETDATE()),
    description NVARCHAR(MAX) NULL,
    created_by_id INT NULL,
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    CONSTRAINT FK_company_transactions_staff
        FOREIGN KEY (created_by_id) REFERENCES staff_users(id)
);
GO

-- ==============================================
-- Staff activity logs (for audit / tracking)
-- ==============================================
CREATE TABLE staff_activity_logs (
    id INT IDENTITY(1,1) PRIMARY KEY,
    staff_id INT NOT NULL,
    staff_role VARCHAR(20) NOT NULL,
    action VARCHAR(100) NOT NULL,
    target_type VARCHAR(50) NULL,
    target_id INT NULL,
    details NVARCHAR(MAX) NULL,
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    CONSTRAINT FK_staff_activity_logs_staff
        FOREIGN KEY (staff_id) REFERENCES staff_users(id)
);
GO

INSERT INTO staff_users(full_name, email, mobile, role, password_hash, is_active)
VALUES ('Main CEO', 'ceo@example.com', '9999999999', 'CEO',
        'PasswordCEO', 1);

-- ==============================================
-- Requests from managers/employees to CEO
-- ==============================================
CREATE TABLE staff_requests (
    id INT IDENTITY(1,1) PRIMARY KEY,
    requester_id INT NOT NULL,
    requester_role VARCHAR(20) NOT NULL,
    request_type VARCHAR(50) NOT NULL,
    payload NVARCHAR(MAX) NULL,
    status VARCHAR(20) NOT NULL DEFAULT('PENDING'),    -- PENDING/APPROVED/REJECTED
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    decided_at DATETIME NULL,
    decided_by_id INT NULL,
    CONSTRAINT FK_staff_requests_requester FOREIGN KEY (requester_id) REFERENCES staff_users(id),
    CONSTRAINT FK_staff_requests_decider FOREIGN KEY (decided_by_id) REFERENCES staff_users(id)
);
GO

-- ==============================================
-- Planning tasks (CEO -> Managers/Employees)
-- ==============================================
CREATE TABLE planning_tasks (
    id INT IDENTITY(1,1) PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    description NVARCHAR(MAX) NULL,
    assignee_id INT NULL,
    created_by_id INT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT('PENDING'),    -- PENDING/IN_PROGRESS/DONE/CANCELLED
    due_date DATE NULL,
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    updated_at DATETIME NOT NULL DEFAULT(GETDATE()),
    CONSTRAINT FK_planning_tasks_creator FOREIGN KEY (created_by_id) REFERENCES staff_users(id)
);
GO

-- Manager PG access mapping
CREATE TABLE manager_pg_access (
    id INT IDENTITY(1,1) PRIMARY KEY,
    manager_id INT NOT NULL,
    pg_id INT NOT NULL,
    can_impersonate BIT NOT NULL DEFAULT(1),
    CONSTRAINT FK_manager_pg_access_manager FOREIGN KEY (manager_id) REFERENCES staff_users(id),
    CONSTRAINT FK_manager_pg_access_pg FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id)
);
GO

-- Manager -> Employee assignment
CREATE TABLE employee_assignments (
    id INT IDENTITY(1,1) PRIMARY KEY,
    manager_id INT NOT NULL,
    employee_id INT NOT NULL,
    pg_id INT NULL,
    created_at DATETIME NOT NULL DEFAULT(GETDATE()),
    CONSTRAINT FK_employee_assignments_manager FOREIGN KEY (manager_id) REFERENCES staff_users(id),
    CONSTRAINT FK_employee_assignments_employee FOREIGN KEY (employee_id) REFERENCES staff_users(id),
    CONSTRAINT FK_employee_assignments_pg FOREIGN KEY (pg_id) REFERENCES pg_list(pg_id)
);
GO

-- Extend owner_complaints (only run once; if columns already exist, skip)
ALTER TABLE owner_complaints
ADD assigned_manager_id INT NULL,
    assigned_employee_id INT NULL,
    work_state VARCHAR(30) NOT NULL DEFAULT('CREATED');
GO

ALTER TABLE owner_complaints
ADD CONSTRAINT FK_complaints_manager FOREIGN KEY (assigned_manager_id) REFERENCES staff_users(id);
GO

ALTER TABLE owner_complaints
ADD CONSTRAINT FK_complaints_employee FOREIGN KEY (assigned_employee_id) REFERENCES staff_users(id);
GO


CREATE TABLE ticket_chat (
    id INT IDENTITY(1,1) PRIMARY KEY,
    complaint_id INT NOT NULL,
    sender_role VARCHAR(20) NOT NULL,
    sender_id INT NOT NULL,
    message NVARCHAR(MAX) NOT NULL,
    created_at DATETIME DEFAULT(GETDATE()),
    FOREIGN KEY(complaint_id) REFERENCES owner_complaints(id)
);
INSERT INTO ticket_chat (sender_role)
VALUES ('OWNER', 'MANAGER', 'EMPLOYEE');

CREATE TABLE employee_pg_requests (
    id INT IDENTITY(1,1) PRIMARY KEY,
    employee_id INT NOT NULL,
    pg_name VARCHAR(200),
    owner_name VARCHAR(100),
    owner_mobile VARCHAR(20),
    address NVARCHAR(MAX),
    city VARCHAR(50),
    status VARCHAR(20) DEFAULT 'PENDING',
    created_at DATETIME DEFAULT(GETDATE()),
    FOREIGN KEY(employee_id) REFERENCES staff_users(id)
);

ALTER TABLE employee_pg_requests
ADD pg_data_json NVARCHAR(MAX);



INSERT INTO employee_assignments (manager_id, employee_id)
SELECT
    CAST(JSON_VALUE(sr.payload, '$.manager_id') AS INT) AS manager_id,
    su.id AS employee_id
FROM staff_requests sr
JOIN staff_users su
    ON su.email = JSON_VALUE(sr.payload, '$.email')
WHERE sr.request_type = 'EMPLOYEE_HIRE'
  AND sr.status = 'APPROVED'
  AND NOT EXISTS (
      SELECT 1
      FROM employee_assignments ea
      WHERE ea.employee_id = su.id
  );

SELECT
    ea.id,
    m.full_name AS manager,
    e.full_name AS employee
FROM employee_assignments ea
JOIN staff_users m ON m.id = ea.manager_id
JOIN staff_users e ON e.id = ea.employee_id;

ALTER TABLE employee_assignments
ADD CONSTRAINT UQ_manager_employee UNIQUE (manager_id, employee_id);

UPDATE ticket_chat
SET message = 'Hello, I need help with my complaint.'
WHERE complaint_id = 2
  AND sender_role = 'EMPLOYEE';

SELECT * 
FROM ticket_chat WHERE complaint_id = 2
ORDER BY created_at DESC;



WHERE id = 2;