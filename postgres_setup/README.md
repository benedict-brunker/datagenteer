# Local Postgres Setup 
> Sets up a postgres database on your local machine. Primarily for data exploration. 

## Steps 

1. Place csv files inside data/ folder. 

2. If you don't have Docker on your machine, download and install <a href=https://www.docker.com/products/docker-desktop/>Docker</a> 

3. From a terminal, navigate to this folder, and run: 

    `docker-compose up -d` 

    This should spin up a docker container that hosts the postgres instance. 


3. If you don't have a database IDE like <a href=https://dbeaver.com/download/enterprise/>DBeaver</a>, install one.


4. Launch DBeaver. Click `New Database Connection` (or CTRL + SHIFT + N). 


5. Copy the settings in `docker-compose.yml` into the Wizard. 

    Database: iLab (try 'postgres' if that doesn't work)
    Port: 5432  
    Username: postgres 
    Password: ilab

6. Import the /sql_scripts folder. 

7. Run these scripts in the following order (execute the whole script): 

        a. `1_setup_denormalized_schema.sql` 

        b. `2_setup_normalized_ingestion.sql` 

        c. `3_setup_normalized_star_shells.sql` 

        d. `4_setup_normalized_star.sql` 

8. Explore the database! 