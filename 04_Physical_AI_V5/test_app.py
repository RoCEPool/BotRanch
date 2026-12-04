from app import parse_description,validate,Request,check_storage

def test_parse():
 p=parse_description('8台机械臂和4台AMR');assert p['arms']==8 and p['amrs']==4

def test_limits():
 validate(Request(description='test',width=3840,height=2160,duration_sec=30))

def test_local():
 assert check_storage('local_demo').name=='local_output'
