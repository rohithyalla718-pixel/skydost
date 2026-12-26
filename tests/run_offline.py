"""Run the dependency-free assertion tests."""
import runpy,pathlib,traceback
def main():
    errors=0
    count=0
    for path in sorted(pathlib.Path(__file__).parent.glob("test_*.py")):
        for key,test in runpy.run_path(str(path)).items():
            if key.startswith('test_') and callable(test):
                count+=1
                try:test()
                except Exception:
                    traceback.print_exc()
                    errors+=1
    print(count,"checks,",errors,"failed")
    return bool(errors)
if __name__=='__main__':raise SystemExit(main())
