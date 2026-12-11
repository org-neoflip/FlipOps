from unittest.mock import MagicMock, patch
from app.connectors.aws import AwsConnector

def test_external_id_and_duration_forwarded():
    sts = MagicMock(); sts.assume_role.return_value = {"Credentials": {"AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "t"}}
    bot = MagicMock(); bot.Session.return_value.client.return_value = sts
    with patch.dict("sys.modules", {"boto3": bot}):
        AwsConnector({"role_arn": "arn:x", "external_id": "ext"}, {})._session()
    kw = sts.assume_role.call_args.kwargs
    assert kw["RoleArn"] == "arn:x" and kw["ExternalId"] == "ext" and kw["DurationSeconds"] == 3600

def test_no_external_id_passes_none():
    sts = MagicMock(); sts.assume_role.return_value = {"Credentials": {"AccessKeyId": "a", "SecretAccessKey": "b", "SessionToken": "t"}}
    bot = MagicMock(); bot.Session.return_value.client.return_value = sts
    with patch.dict("sys.modules", {"boto3": bot}):
        AwsConnector({"role_arn": "arn:x"}, {})._session()
    assert "ExternalId" not in sts.assume_role.call_args.kwargs
