"""Local administrator CLI for account provisioning."""
import argparse
from getpass import getpass
from .auth import Accounts, ROLES

def main():
    p=argparse.ArgumentParser()
    p.add_argument("username")
    p.add_argument("--role",required=True,choices=ROLES)
    p.add_argument("--employee-id")
    a=p.parse_args()
    pw=getpass("Password (at least 12 characters): ")
    if pw!=getpass("Repeat password: "): p.error("Passwords differ")
    try: Accounts().provision(a.username,pw,a.role,a.employee_id)
    except (ValueError,LookupError) as exc: p.error(str(exc))
    print("Account provisioned; previous sessions revoked.")

if __name__=="__main__":
    main()
