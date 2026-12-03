import pytest
from django.urls import reverse


@pytest.mark.django_db
@pytest.mark.parametrize("url_name", ["home", "inventory:list"])
def test_anonymous_requests_redirect_to_login_but_login_page_is_open(client, url_name):
    url = reverse(url_name)

    response = client.get(url)

    assert response.status_code == 302
    assert response["Location"] == f"{reverse('login')}?next={url}"
    assert client.get(reverse("login")).status_code == 200
