from pathlib import Path
import os,json,subprocess,sys
root=Path.home()/'Documents/Codex/tfs-sdk';env=os.environ.copy();env.update(json.loads((root/'environment.json').read_text()))
env['_CL_']='/Z7'
vc=root/'msvc/VC/Tools/MSVC/14.44.35207';bin=vc/'bin/Hostx64/x64';sdk=root/'winsdk/bin/10.0.26100.0/x64'
build=root/'tfs-build';src=Path('work/internal_bot/portable_project').resolve();build.mkdir(exist_ok=True)
args=['cmake','-S',str(src),'-B',str(build),'-G','Ninja','-DCMAKE_BUILD_TYPE=Release','-DCMAKE_TRY_COMPILE_CONFIGURATION=Release','-DCMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded','-DCMAKE_C_FLAGS_DEBUG=/Od /Z7','-DCMAKE_CXX_FLAGS_DEBUG=/Od /Z7','-DCMAKE_C_COMPILER='+(bin/'cl.exe').as_posix(),'-DCMAKE_CXX_COMPILER='+(bin/'cl.exe').as_posix(),'-DCMAKE_RC_COMPILER='+(sdk/'rc.exe').as_posix(),'-DCMAKE_MT='+(sdk/'mt.exe').as_posix(),'-DCMAKE_MAKE_PROGRAM='+(root/'ninja/ninja.exe').as_posix()]
with (build/'configure.log').open('w',encoding='utf-8') as log:result=subprocess.run(args,env=env,stdout=log,stderr=subprocess.STDOUT)
print((build/'configure.log').read_text(errors='replace')[-5500:])
if result.returncode:sys.exit(result.returncode)
with (build/'build.log').open('w',encoding='utf-8') as log:result=subprocess.run(['cmake','--build',str(build),'--parallel','3'],env=env,stdout=log,stderr=subprocess.STDOUT)
print('BUILD_RETURN',result.returncode);print((build/'build.log').read_text(errors='replace')[-6000:]);sys.exit(result.returncode)
