import pytest
import boto3
from moto import mock_aws
from kart.storage import S3Storage


@pytest.fixture
def s3_bucket():
    with mock_aws():
        conn = boto3.client("s3", region_name="us-east-1")
        conn.create_bucket(Bucket="test-bucket")
        yield "test-bucket"


class TestS3Storage:
    def test_put_and_get(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.put("foo/bar.pkl", b"hello")
            assert storage.get("foo/bar.pkl") == b"hello"

    def test_get_missing_returns_none(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            assert storage.get("nonexistent.pkl") is None

    def test_exists_true(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.put("key.pkl", b"data")
            assert storage.exists("key.pkl") is True

    def test_exists_false(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            assert storage.exists("missing.pkl") is False

    def test_delete(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.put("key.pkl", b"data")
            storage.delete("key.pkl")
            assert storage.get("key.pkl") is None

    def test_delete_nonexistent_is_noop(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.delete("ghost.pkl")  # should not raise

    def test_list_all(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.put("a/1.pkl", b"1")
            storage.put("a/2.pkl", b"2")
            storage.put("b/3.pkl", b"3")
            keys = list(storage.list())
            assert sorted(keys) == ["a/1.pkl", "a/2.pkl", "b/3.pkl"]

    def test_list_with_prefix(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket)
            storage.put("a/1.pkl", b"1")
            storage.put("a/2.pkl", b"2")
            storage.put("b/3.pkl", b"3")
            keys = list(storage.list("a/"))
            assert sorted(keys) == ["a/1.pkl", "a/2.pkl"]

    def test_prefix_parameter(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket, prefix="myproject")
            storage.put("fn/abc.pkl", b"data")
            # key stored under myproject/fn/abc.pkl in S3
            raw = boto3.client("s3", region_name="us-east-1").get_object(
                Bucket=s3_bucket, Key="myproject/fn/abc.pkl"
            )
            assert raw["Body"].read() == b"data"
            # get/exists/delete use the logical key (without prefix)
            assert storage.get("fn/abc.pkl") == b"data"

    def test_list_with_prefix_param(self, s3_bucket):
        with mock_aws():
            storage = S3Storage(s3_bucket, prefix="proj")
            storage.put("a/1.pkl", b"1")
            storage.put("b/2.pkl", b"2")
            keys = list(storage.list())
            assert sorted(keys) == ["a/1.pkl", "b/2.pkl"]
