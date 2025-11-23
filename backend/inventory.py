#!/usr/bin/env python3
"""
Full AWS inventory collectors for web + CLI.
- generate_inventory(...) returns a dict of results.
- Attempts to auto-install missing packages.
"""
from datetime import datetime
from functools import wraps
import importlib
import subprocess
import sys
import traceback
from typing import Optional, List, Dict, Any
import json

# Auto-install missing packages that the script depends on
_REQUIRED_PACKAGES = ["boto3", "pandas", "openpyxl", "xlsxwriter"]
for _pkg in _REQUIRED_PACKAGES:
    try:
        importlib.import_module(_pkg)
    except Exception:
        try:
            print(f"[INFO] Installing missing package: {_pkg}")
            subprocess.check_call([sys.executable, "-m", "pip", "install", _pkg])
            importlib.import_module(_pkg)
            print(f"[INFO] Installed {_pkg}")
        except Exception:
            print(f"[WARN] Failed to install {_pkg}; continuing (some features may not work)")

import boto3
from botocore.exceptions import ClientError, NoCredentialsError
import pandas as pd

# choose excel engine (xlsxwriter preferred, fall back to openpyxl)
try:
    import xlsxwriter  # noqa: F401
    EXCEL_ENGINE = "xlsxwriter"
except Exception:
    EXCEL_ENGINE = "openpyxl"

TIMESTAMP = datetime.now().strftime("%Y%m%d_%H%M%S")
EXCEL_FILE = f"aws_inventory_all_regions_{TIMESTAMP}.xlsx"
JSON_FILE = f"aws_inventory_all_regions_{TIMESTAMP}.json"
HTML_FILE = f"aws_inventory_all_regions_{TIMESTAMP}.html"

_session: Optional[boto3.Session] = None
EC2_REGIONS: List[str] = []


# ----------------- utilities -----------------

def tags_to_str(tags):
    if not tags:
        return ""
    return ", ".join(f"{t.get('Key')}={t.get('Value')}" for t in (tags or []))


def safe_call(default=None):
    def _wrap(fn):
        @wraps(fn)
        def inner(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except ClientError as e:
                print(f"[ERROR] {fn.__name__} failed: {e}")
                return default
            except Exception as e:
                print(f"[ERROR] Unexpected error in {fn.__name__}: {e}")
                traceback.print_exc()
                return default
        return inner
    return _wrap


def _client(service_name: str, region_name: Optional[str] = None):
    global _session
    if _session is None:
        _session = boto3.Session()
    return _session.client(service_name, region_name=region_name) if region_name else _session.client(service_name)


def get_enabled_regions() -> List[str]:
    global _session
    if _session is None:
        _session = boto3.Session()
    try:
        ec2 = _session.client("ec2", region_name="us-east-1")
        resp = ec2.describe_regions(AllRegions=False)
        return [r["RegionName"] for r in resp.get("Regions", [])]
    except Exception:
        return _session.get_available_regions("ec2")


def init_session(aws_access_key_id: Optional[str] = None,
                 aws_secret_access_key: Optional[str] = None,
                 aws_session_token: Optional[str] = None,
                 profile_name: Optional[str] = None,
                 regions: Optional[List[str]] = None):
    global _session, EC2_REGIONS
    if profile_name:
        _session = boto3.Session(profile_name=profile_name)
    else:
        _session = boto3.Session(
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
            aws_session_token=aws_session_token,
        )
    try:
        sts = _session.client("sts")
        identity = sts.get_caller_identity()
        print(f"[OK] Logged in as: {identity.get('Arn')}")
    except NoCredentialsError:
        raise
    except Exception as e:
        print(f"[WARN] Could not validate credentials: {e}")

    EC2_REGIONS = regions if regions else get_enabled_regions()
    return _session


# ----------------- collectors (regional) -----------------

@safe_call(default=[])
def collect_ec2_instances(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    paginator = ec2.get_paginator("describe_instances")
    for page in paginator.paginate():
        for res in page.get("Reservations", []):
            for i in res.get("Instances", []):
                rows.append({
                    "Region": region,
                    "InstanceId": i.get("InstanceId"),
                    "InstanceType": i.get("InstanceType"),
                    "State": i.get("State", {}).get("Name"),
                    "Tags": tags_to_str(i.get("Tags")),
                    "Raw": i
                })
    return rows


@safe_call(default=[])
def collect_ebs_volumes(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    paginator = ec2.get_paginator("describe_volumes")
    for page in paginator.paginate():
        for v in page.get("Volumes", []):
            rows.append({
                "Region": region,
                "VolumeId": v.get("VolumeId"),
                "State": v.get("State"),
                "SizeGiB": v.get("Size"),
                "Attachments": [a.get("InstanceId") for a in v.get("Attachments", [])],
                "Tags": tags_to_str(v.get("Tags")),
                "Raw": v
            })
    return rows


@safe_call(default=[])
def collect_amis(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_images(Owners=["self"])
    for img in resp.get("Images", []):
        rows.append({
            "Region": region,
            "ImageId": img.get("ImageId"),
            "Name": img.get("Name"),
            "State": img.get("State"),
            "Tags": tags_to_str(img.get("Tags")),
            "Raw": img
        })
    return rows


@safe_call(default=[])
def collect_snapshots(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    paginator = ec2.get_paginator("describe_snapshots")
    for page in paginator.paginate(OwnerIds=["self"]):
        for s in page.get("Snapshots", []):
            rows.append({
                "Region": region,
                "SnapshotId": s.get("SnapshotId"),
                "VolumeId": s.get("VolumeId"),
                "State": s.get("State"),
                "StartTime": str(s.get("StartTime")),
                "Tags": tags_to_str(s.get("Tags")),
                "Raw": s
            })
    return rows


@safe_call(default=[])
def collect_vpcs(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_vpcs()
    for v in resp.get("Vpcs", []):
        rows.append({
            "Region": region,
            "VpcId": v.get("VpcId"),
            "CidrBlock": v.get("CidrBlock"),
            "IsDefault": v.get("IsDefault"),
            "Tags": tags_to_str(v.get("Tags")),
            "Raw": v
        })
    return rows


@safe_call(default=[])
def collect_subnets(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_subnets()
    for s in resp.get("Subnets", []):
        rows.append({
            "Region": region,
            "SubnetId": s.get("SubnetId"),
            "VpcId": s.get("VpcId"),
            "CidrBlock": s.get("CidrBlock"),
            "AvailabilityZone": s.get("AvailabilityZone"),
            "Tags": tags_to_str(s.get("Tags")),
            "Raw": s
        })
    return rows


@safe_call(default=[])
def collect_route_tables(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_route_tables()
    for rt in resp.get("RouteTables", []):
        rows.append({
            "Region": region,
            "RouteTableId": rt.get("RouteTableId"),
            "VpcId": rt.get("VpcId"),
            "Associations": [a.get("SubnetId") or a.get("GatewayId") for a in rt.get("Associations", [])],
            "Raw": rt
        })
    return rows


@safe_call(default=[])
def collect_igws(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_internet_gateways()
    for igw in resp.get("InternetGateways", []):
        rows.append({
            "Region": region,
            "InternetGatewayId": igw.get("InternetGatewayId"),
            "Attachments": [a.get("VpcId") for a in igw.get("Attachments", [])] if igw.get("Attachments") else [],
            "Tags": tags_to_str(igw.get("Tags")),
            "Raw": igw
        })
    return rows


@safe_call(default=[])
def collect_nat_gateways(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    paginator = ec2.get_paginator("describe_nat_gateways")
    for page in paginator.paginate():
        for ng in page.get("NatGateways", []):
            rows.append({
                "Region": region,
                "NatGatewayId": ng.get("NatGatewayId"),
                "State": ng.get("State"),
                "SubnetId": ng.get("SubnetId"),
                "VpcId": ng.get("VpcId"),
                "Raw": ng
            })
    return rows


@safe_call(default=[])
def collect_nacls(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_network_acls()
    for acl in resp.get("NetworkAcls", []):
        rows.append({
            "Region": region,
            "NetworkAclId": acl.get("NetworkAclId"),
            "VpcId": acl.get("VpcId"),
            "EntriesCount": len(acl.get("Entries", [])),
            "Raw": acl
        })
    return rows


@safe_call(default=[])
def collect_eips(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_addresses()
    for a in resp.get("Addresses", []):
        rows.append({
            "Region": region,
            "PublicIp": a.get("PublicIp"),
            "AllocationId": a.get("AllocationId"),
            "InstanceId": a.get("InstanceId"),
            "NetworkInterfaceId": a.get("NetworkInterfaceId"),
            "Raw": a
        })
    return rows


@safe_call(default=[])
def collect_security_groups(region: str):
    ec2 = _client("ec2", region_name=region)
    rows = []
    resp = ec2.describe_security_groups()
    for sg in resp.get("SecurityGroups", []):
        rows.append({
            "Region": region,
            "GroupId": sg.get("GroupId"),
            "GroupName": sg.get("GroupName"),
            "VpcId": sg.get("VpcId"),
            "Description": sg.get("Description"),
            "Raw": sg
        })
    return rows


@safe_call(default=[])
def collect_classic_elb(region: str):
    elb = _client("elb", region_name=region)
    rows = []
    paginator = elb.get_paginator("describe_load_balancers")
    for page in paginator.paginate():
        for lb in page.get("LoadBalancerDescriptions", []):
            rows.append({
                "Region": region,
                "LoadBalancerName": lb.get("LoadBalancerName"),
                "Scheme": lb.get("Scheme"),
                "DNSName": lb.get("DNSName"),
                "Raw": lb
            })
    return rows


@safe_call(default=[])
def collect_elbv2(region: str):
    elbv2 = _client("elbv2", region_name=region)
    rows = []
    paginator = elbv2.get_paginator("describe_load_balancers")
    for page in paginator.paginate():
        for lb in page.get("LoadBalancers", []):
            rows.append({
                "Region": region,
                "LoadBalancerArn": lb.get("LoadBalancerArn"),
                "Name": lb.get("LoadBalancerName"),
                "Type": lb.get("Type"),
                "DNSName": lb.get("DNSName"),
                "Raw": lb
            })
    return rows


@safe_call(default=[])
def collect_target_groups(region: str):
    elbv2 = _client("elbv2", region_name=region)
    rows = []
    paginator = elbv2.get_paginator("describe_target_groups")
    for page in paginator.paginate():
        for tg in page.get("TargetGroups", []):
            rows.append({
                "Region": region,
                "TargetGroupArn": tg.get("TargetGroupArn"),
                "Name": tg.get("TargetGroupName"),
                "Protocol": tg.get("Protocol"),
                "Port": tg.get("Port"),
                "Raw": tg
            })
    return rows


@safe_call(default=[])
def collect_rds(region: str):
    rds = _client("rds", region_name=region)
    rows = []
    paginator = rds.get_paginator("describe_db_instances")
    for page in paginator.paginate():
        for db in page.get("DBInstances", []):
            rows.append({
                "Region": region,
                "DBInstanceIdentifier": db.get("DBInstanceIdentifier"),
                "Engine": db.get("Engine"),
                "DBInstanceStatus": db.get("DBInstanceStatus"),
                "Raw": db
            })
    return rows


@safe_call(default=[])
def collect_dynamodb(region: str):
    ddb = _client("dynamodb", region_name=region)
    rows = []
    paginator = ddb.get_paginator("list_tables")
    for page in paginator.paginate():
        for tbl in page.get("TableNames", []):
            rows.append({"Region": region, "TableName": tbl})
    return rows


@safe_call(default=[])
def collect_efs(region: str):
    efs = _client("efs", region_name=region)
    rows = []
    paginator = efs.get_paginator("describe_file_systems")
    for page in paginator.paginate():
        for fs in page.get("FileSystems", []):
            rows.append({
                "Region": region,
                "FileSystemId": fs.get("FileSystemId"),
                "SizeInBytes": fs.get("SizeInBytes", {}),
                "PerformanceMode": fs.get("PerformanceMode"),
                "Raw": fs
            })
    return rows


@safe_call(default=[])
def collect_elasticache(region: str):
    try:
        ec = _client("elasticache", region_name=region)
        rows = []
        resp = ec.describe_cache_clusters(ShowCacheNodeInfo=False)
        for c in resp.get("CacheClusters", []):
            rows.append({
                "Region": region,
                "CacheClusterId": c.get("CacheClusterId"),
                "Engine": c.get("Engine"),
                "CacheNodeType": c.get("CacheNodeType"),
                "Raw": c
            })
        return rows
    except Exception:
        return []


# ----------------- collectors (global) -----------------

@safe_call(default=[])
def collect_s3_global(_region=None):
    s3 = _client("s3")
    rows = []
    resp = s3.list_buckets()
    for b in resp.get("Buckets", []):
        rows.append({"BucketName": b.get("Name"), "CreationDate": str(b.get("CreationDate")), "Raw": b})
    return rows


@safe_call(default=[])
def collect_cloudfront_global(_region=None):
    cf = _client("cloudfront")
    rows = []
    resp = cf.list_distributions()
    for dist in resp.get("DistributionList", {}).get("Items", []):
        rows.append({"Id": dist.get("Id"), "DomainName": dist.get("DomainName"), "Raw": dist})
    return rows


@safe_call(default=[])
def collect_lambda(region: str):
    lam = _client("lambda", region_name=region)
    rows = []
    paginator = lam.get_paginator("list_functions")
    for page in paginator.paginate():
        for f in page.get("Functions", []):
            rows.append({"Region": region, "FunctionName": f.get("FunctionName"), "Runtime": f.get("Runtime"), "Raw": f})
    return rows


@safe_call(default=[])
def collect_apigw_v1(region: str):
    apig = _client("apigateway", region_name=region)
    rows = []
    paginator = apig.get_paginator("get_rest_apis")
    for page in paginator.paginate():
        for a in page.get("items", []):
            rows.append({"Region": region, "Id": a.get("id"), "Name": a.get("name"), "Raw": a})
    return rows


@safe_call(default=[])
def collect_apigw_v2(region: str):
    apig = _client("apigatewayv2", region_name=region)
    rows = []
    paginator = apig.get_paginator("get_apis")
    for page in paginator.paginate():
        for a in page.get("Items", []):
            rows.append({"Region": region, "ApiId": a.get("ApiId"), "Name": a.get("Name"), "ProtocolType": a.get("ProtocolType"), "Raw": a})
    return rows


@safe_call(default=[])
def collect_cw_alarms(region: str):
    cw = _client("cloudwatch", region_name=region)
    rows = []
    paginator = cw.get_paginator("describe_alarms")
    for page in paginator.paginate():
        for a in page.get("MetricAlarms", []):
            rows.append({"Region": region, "AlarmName": a.get("AlarmName"), "StateValue": a.get("StateValue"), "Raw": a})
    return rows


@safe_call(default=[])
def collect_cw_log_groups(region: str):
    logs = _client("logs", region_name=region)
    rows = []
    paginator = logs.get_paginator("describe_log_groups")
    for page in paginator.paginate():
        for g in page.get("logGroups", []):
            rows.append({"Region": region, "LogGroupName": g.get("logGroupName"), "RetentionInDays": g.get("retentionInDays"), "Raw": g})
    return rows


@safe_call(default=[])
def collect_ecs(region: str):
    ecs = _client("ecs", region_name=region)
    rows = []
    paginator = ecs.get_paginator("list_clusters")
    for page in paginator.paginate():
        for arn in page.get("clusterArns", []):
            rows.append({"Region": region, "ClusterArn": arn})
    return rows


@safe_call(default=[])
def collect_eks(region: str):
    eks = _client("eks", region_name=region)
    rows = []
    resp = eks.list_clusters()
    for name in resp.get("clusters", []):
        rows.append({"Region": region, "ClusterName": name})
    return rows


@safe_call(default=[])
def collect_ecr(region: str):
    ecr = _client("ecr", region_name=region)
    rows = []
    paginator = ecr.get_paginator("describe_repositories")
    for page in paginator.paginate():
        for r in page.get("repositories", []):
            rows.append({"Region": region, "RepositoryName": r.get("repositoryName"), "RepositoryArn": r.get("repositoryArn"), "Raw": r})
    return rows


@safe_call(default=[])
def collect_iam_users(_region=None):
    iam = _client("iam")
    rows = []
    paginator = iam.get_paginator("list_users")
    for page in paginator.paginate():
        for u in page.get("Users", []):
            rows.append({"UserName": u.get("UserName"), "UserId": u.get("UserId"), "Arn": u.get("Arn"), "Raw": u})
    return rows


@safe_call(default=[])
def collect_iam_roles(_region=None):
    iam = _client("iam")
    rows = []
    paginator = iam.get_paginator("list_roles")
    for page in paginator.paginate():
        for r in page.get("Roles", []):
            rows.append({"RoleName": r.get("RoleName"), "RoleId": r.get("RoleId"), "Arn": r.get("Arn"), "Raw": r})
    return rows


@safe_call(default=[])
def collect_sns(region: str):
    sns = _client("sns", region_name=region)
    rows = []
    paginator = sns.get_paginator("list_topics")
    for page in paginator.paginate():
        for t in page.get("Topics", []):
            rows.append({"Region": region, "TopicArn": t.get("TopicArn"), "Raw": t})
    return rows


@safe_call(default=[])
def collect_sqs(region: str):
    sqs = _client("sqs", region_name=region)
    rows = []
    resp = sqs.list_queues()
    for q in resp.get("QueueUrls", []):
        rows.append({"Region": region, "QueueUrl": q})
    return rows


@safe_call(default=[])
def collect_kms(region: str):
    kms = _client("kms", region_name=region)
    rows = []
    paginator = kms.get_paginator("list_keys")
    for page in paginator.paginate():
        for k in page.get("Keys", []):
            rows.append({"Region": region, "KeyId": k.get("KeyId"), "KeyArn": k.get("KeyArn"), "Raw": k})
    return rows


@safe_call(default=[])
def collect_cloudtrail(region: str):
    ct = _client("cloudtrail", region_name=region)
    rows = []
    resp = ct.describe_trails()
    for t in resp.get("trailList", []):
        rows.append({"Region": region, "Name": t.get("Name"), "TrailARN": t.get("TrailARN"), "Raw": t})
    return rows


@safe_call(default=[])
def collect_guardduty(region: str):
    gd = _client("guardduty", region_name=region)
    rows = []
    resp = gd.list_detectors()
    for d in resp.get("DetectorIds", []):
        rows.append({"Region": region, "DetectorId": d})
    return rows


@safe_call(default=[])
def collect_wafv2(region: str):
    waf = _client("wafv2", region_name=region)
    rows = []
    try:
        resp = waf.list_web_acls(Scope="REGIONAL")
        for w in resp.get("WebACLs", []):
            rows.append({"Region": region, "Name": w.get("Name"), "Id": w.get("Id"), "Raw": w})
    except Exception:
        pass
    return rows


@safe_call(default=[])
def collect_stepfunctions(region: str):
    sfn = _client("stepfunctions", region_name=region)
    rows = []
    paginator = sfn.get_paginator("list_state_machines")
    for page in paginator.paginate():
        for m in page.get("stateMachines", []):
            rows.append({"Region": region, "Name": m.get("name"), "StateMachineArn": m.get("stateMachineArn"), "Raw": m})
    return rows


# ----------------- registry -----------------

REGIONAL_SERVICES = {
    "EC2_Instances": collect_ec2_instances,
    "EBS_Volumes": collect_ebs_volumes,
    "AMIs": collect_amis,
    "Snapshots": collect_snapshots,
    "VPCs": collect_vpcs,
    "Subnets": collect_subnets,
    "RouteTables": collect_route_tables,
    "InternetGateways": collect_igws,
    "NATGateways": collect_nat_gateways,
    "NetworkACLs": collect_nacls,
    "ElasticIPs": collect_eips,
    "SecurityGroups": collect_security_groups,
    "ClassicELB": collect_classic_elb,
    "ALB_NLB": collect_elbv2,
    "TargetGroups": collect_target_groups,
    "RDS": collect_rds,
    "DynamoDB": collect_dynamodb,
    "EFS": collect_efs,
    "ElastiCache": collect_elasticache,
    "Lambda": collect_lambda,
    "APIGatewayV1": collect_apigw_v1,
    "APIGatewayV2": collect_apigw_v2,
    "CloudWatchAlarms": collect_cw_alarms,
    "CloudWatchLogGroups": collect_cw_log_groups,
    "ECS": collect_ecs,
    "EKS": collect_eks,
    "ECR": collect_ecr,
    "SNS": collect_sns,
    "SQS": collect_sqs,
    "KMS": collect_kms,
    "CloudTrail": collect_cloudtrail,
    "GuardDuty": collect_guardduty,
    "WAFv2": collect_wafv2,
    "StepFunctions": collect_stepfunctions,
}

GLOBAL_SERVICES = {
    "S3": collect_s3_global,
    "CloudFront": collect_cloudfront_global,
    "IAM_Users": collect_iam_users,
    "IAM_Roles": collect_iam_roles,
}

ENABLED_REGIONAL = list(REGIONAL_SERVICES.keys())
ENABLED_GLOBAL = list(GLOBAL_SERVICES.keys())


# ----------------- helpers for writing Excel -----------------

def _normalize_rows_for_df(rows: List[Dict[str, Any]]) -> pd.DataFrame:
    """
    Convert list of dicts (rows) into a DataFrame while sanitizing nested objects.
    Converts non-scalar values to JSON strings to avoid DataFrame / Excel write failures.
    """
    if not rows:
        return pd.DataFrame()
    clean_rows = []
    for r in rows:
        cr = {}
        for k, v in r.items():
            # keep simple scalars
            if isinstance(v, (str, int, float, bool)) or v is None:
                cr[k] = v
            else:
                try:
                    cr[k] = json.dumps(v, default=str)
                except Exception:
                    cr[k] = str(v)
        clean_rows.append(cr)
    return pd.DataFrame(clean_rows)


# ----------------- main generator -----------------

def generate_inventory(aws_access_key_id: Optional[str] = None,
                       aws_secret_access_key: Optional[str] = None,
                       aws_session_token: Optional[str] = None,
                       profile_name: Optional[str] = None,
                       regions: Optional[List[str]] = None,
                       enabled_regional: Optional[List[str]] = None,
                       enabled_global: Optional[List[str]] = None,
                       write_files: bool = False) -> Dict[str, Any]:
    init_session(aws_access_key_id, aws_secret_access_key, aws_session_token, profile_name, regions)

    svc_regional = enabled_regional if enabled_regional is not None else ENABLED_REGIONAL
    svc_global = enabled_global if enabled_global is not None else ENABLED_GLOBAL

    all_results: Dict[str, Any] = {}

    for svc_name in svc_global:
        func = GLOBAL_SERVICES.get(svc_name)
        if func:
            all_results[svc_name] = func(None)

    for svc_name in svc_regional:
        func = REGIONAL_SERVICES.get(svc_name)
        svc_results = {}
        if func:
            for region in EC2_REGIONS:
                svc_results[region] = func(region)
        all_results[svc_name] = svc_results

    if write_files:
        # JSON (safe)
        try:
            with open(JSON_FILE, "w", encoding="utf-8") as jf:
                json.dump(all_results, jf, default=str, indent=2)
        except Exception as e:
            print(f"[WARN] Could not write JSON file: {e}")

        # EXCEL: robustly write all services and regions, converting nested objects to strings
        try:
            with pd.ExcelWriter(EXCEL_FILE, engine=EXCEL_ENGINE) as writer:
                # write global services (each as its own sheet)
                for svc_name in svc_global:
                    data = all_results.get(svc_name, [])
                    if not data:
                        # create empty sheet with a note to keep consistent output
                        pd.DataFrame([{"Info": "No data"}]).to_excel(writer, sheet_name=svc_name[:31], index=False)
                        continue
                    df = _normalize_rows_for_df(data)
                    # if df empty create small placeholder
                    if df.empty:
                        pd.DataFrame([{"Info": "No data"}]).to_excel(writer, sheet_name=svc_name[:31], index=False)
                    else:
                        df.to_excel(writer, sheet_name=svc_name[:31], index=False)

                # write regional services: each service -> one sheet per region
                for svc_name in svc_regional:
                    svc_data = all_results.get(svc_name, {})
                    if not isinstance(svc_data, dict):
                        continue
                    for region, rows in svc_data.items():
                        sheet_name = f"{svc_name}_{region}"[:31]
                        if not rows:
                            pd.DataFrame([{"Info": "No data"}]).to_excel(writer, sheet_name=sheet_name, index=False)
                            continue
                        df = _normalize_rows_for_df(rows)
                        if df.empty:
                            pd.DataFrame([{"Info": "No data"}]).to_excel(writer, sheet_name=sheet_name, index=False)
                        else:
                            # avoid duplicate sheet names; pandas will handle but ensure uniqueness
                            df.to_excel(writer, sheet_name=sheet_name, index=False)
        except Exception as e:
            print(f"[WARN] Could not write Excel file: {e}")
            traceback.print_exc()

        # HTML (safe)
        try:
            html_parts = [
                "<html><head><title>AWS Inventory Report</title>",
                "<style>body{font-family:Arial, sans-serif;} table{border-collapse:collapse;margin-bottom:40px;font-size:12px;} th,td{border:1px solid #999;padding:4px;} th{background:#f2f2f2;}</style></head><body>",
                f"<h1>AWS Inventory Report - {TIMESTAMP}</h1>"
            ]
            for svc_name, rows in all_results.items():
                html_parts.append(f"<h2>{svc_name}</h2>")
                if isinstance(rows, dict):
                    for region, rrows in rows.items():
                        html_parts.append(f"<h3>{region}</h3>")
                        if not rrows:
                            html_parts.append("<p>No items</p>")
                            continue
                        df = _normalize_rows_for_df(rrows)
                        html_parts.append(df.to_html(index=False, escape=False))
                else:
                    if not rows:
                        html_parts.append("<p>No items</p>")
                        continue
                    df = _normalize_rows_for_df(rows)
                    html_parts.append(df.to_html(index=False, escape=False))
            html_parts.append("</body></html>")
            with open(HTML_FILE, "w", encoding="utf-8") as hf:
                hf.write("\n".join(html_parts))
        except Exception as e:
            print(f"[WARN] Could not write HTML file: {e}")
            traceback.print_exc()

    return all_results


def main():
    print("Starting AWS inventory scan (full services)...")
    print(f"Excel Output : {EXCEL_FILE}")
    print(f"JSON Output  : {JSON_FILE}")
    print(f"HTML Output  : {HTML_FILE}")
    try:
        results = generate_inventory(write_files=True)
        print("\n✅ Inventory completed successfully!")
    except Exception as e:
        print(f"[ERROR] Inventory failed: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
