from sqlalchemy import create_engine, text
e = create_engine('postgresql+psycopg2://postgres:ilab@localhost:5433/iLab')
with e.connect() as c:
    c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE pid != pg_backend_pid() AND datname = 'iLab'"))
    c.commit()
    print('All connections terminated')