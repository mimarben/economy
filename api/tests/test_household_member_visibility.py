from models import Household, HouseholdMember, User, UserRoleEnum
from services.households.household_member_service import HouseholdMemberService


def _user(name: str, dni: str) -> User:
    return User(
        name=name,
        surname1="Test",
        dni=dni,
        email=f"{dni}@test.com",
        password="hashed-password",
        role=UserRoleEnum.USER,
        active=True,
    )


def test_household_member_list_includes_all_members_of_user_households(db_session):
    owner = _user("Owner", "11111111H")
    wife = _user("Wife", "22222222J")
    db_session.add_all([owner, wife])
    db_session.flush()

    household = Household(name="Home", address="Street 1", active=True)
    db_session.add(household)
    db_session.flush()
    owner_member = HouseholdMember(
        household_id=household.id,
        user_id=owner.id,
        role="husband",
        active=True,
    )
    wife_member = HouseholdMember(
        household_id=household.id,
        user_id=wife.id,
        role="wife",
        active=True,
    )
    db_session.add_all([owner_member, wife_member])
    db_session.commit()

    service = HouseholdMemberService(db_session)
    members = service.get_all_for_user(owner.id)

    assert {member.id for member in members} == {owner_member.id, wife_member.id}
    assert service.get_by_id_for_user(wife_member.id, owner.id) is not None
    assert service.delete_for_user(wife_member.id, owner.id) is True
    assert service.get_by_id_for_user(wife_member.id, owner.id) is None
