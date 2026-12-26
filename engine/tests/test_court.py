from engine.court import court_opinion

COLUMNS = """United States Court of Appeals
FOR THE NINTH CIRCUIT
___________
No. 11-2222
___________
Maria Lopez, *
*
Petitioner, *
* Petition for Review of an Order
v. * of the Board of Immigration
* Appeals.
John Q. Public, Attorney *
General of the United States, *
Respondent. *
___________
Submitted: March 1, 2011
Filed: June 9, 2011
Maria Lopez petitions for review."""
SLIP = """SUPREME COURT OF THE UNITED STATES
Syllabus
ACME ENTERPRISES ET AL. v. SMITH,
SECRETARY OF COMMERCE
No. 22-1. Argued January 17, 2024. Decided June 28, 2024"""


def test_two_column_caption():
    assert court_opinion(COLUMNS) == ("Lopez v. Public (court opinion, United States Court of Appeals for the Ninth Circuit)", "June 9, 2011")


def test_one_line_caption():
    title, filed = court_opinion(SLIP)
    assert title.startswith("Acme Enterprises Et Al v. Smith (court opinion, Supreme Court") and filed == "June 28, 2024"


def test_other_documents_are_left_alone():
    assert court_opinion("Annual report 2025\nSales rose. The company v. its rivals is a long story.") is None
    assert court_opinion("The Supreme Court of the United States\nA visitor guide with opening hours.") is None
