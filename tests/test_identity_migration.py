"""Prove the migration adopts a pre-existing database instead of adding twice."""

import subprocess
import sys


def test_adopts_existing_columns_and_preserves_values():
    program = """
import os, sys
sys.path[:0] = PATHS
os.environ['DJANGO_SETTINGS_MODULE']='config.settings.test'
import django
django.setup()
from django.conf import settings
from django.core.management import call_command
from django.db import connection
assert settings.DATABASES['default']['NAME']==':memory:'
call_command('migrate','accounts','0002',verbosity=0)
with connection.cursor() as c:
    for name in ('person_id','person_code','firebase_uid','full_name','phone','joining_date','ending_date'):
        c.execute('ALTER TABLE accounts_user ADD COLUMN '+name+' TEXT NULL')
    c.execute("INSERT INTO accounts_user(password,is_superuser,is_staff,is_active,date_joined,email,role,first_name,last_name,department,designation,must_change_password,person_code,full_name) VALUES('!',0,0,1,CURRENT_TIMESTAMP,'preserve@example.invalid','INTERN','Existing','Intern','','',0,'TL-INT-101','Preserved Full Name')")
call_command('migrate','accounts','0003',verbosity=0)
with connection.cursor() as c:
    c.execute('SELECT person_code,full_name FROM accounts_user')
    assert c.fetchone()==('TL-INT-101','Preserved Full Name')
print('Existing columns adopted; profile values preserved.')
""".replace("PATHS", repr(sys.path))
    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
