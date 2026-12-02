CREATE TABLE students (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    person_status ENUM('student','staff') NOT NULL,
    matric_no VARCHAR(50) UNIQUE NOT NULL,
    course VARCHAR(50),
    image_path VARCHAR(255) NOT NULL
);


