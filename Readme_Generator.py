import os
import argparse
import requests
import time
from dotenv import load_dotenv

load_dotenv()

# Allowed text-like extensions
TEXT_EXTS = {
    ".py", ".js", ".jsx", ".ts", ".java", ".c", ".cpp", ".sh",
    ".md", ".json", ".yml", ".yaml", ".html", ".css"
}
EXT_TO_LANG = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "React (JSX)",
    ".ts": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".cpp": "C++",
    ".sh": "Shell",
    ".md": "Markdown"
}


#--------Github Helpers--------

def get_repo_tree(owner, repo, branch, token):
    headers = {"Authorization": f"token {token}"} if token else {}

    # Step 1: Get branch info to fetch latest commit SHA
    branch_url = f"https://api.github.com/repos/{owner}/{repo}/branches/{branch}"
    branch_res = requests.get(branch_url, headers=headers)
    branch_res.raise_for_status() #if any error raise status
    commit_sha = branch_res.json()["commit"]["sha"]

    # Step 2: Fetch tree using commit SHA
    tree_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{commit_sha}?recursive=1"
    tree_res = requests.get(tree_url, headers=headers)
    tree_res.raise_for_status()
    return [f for f in tree_res.json()["tree"] if f["type"] == "blob"]

def download_files(owner,repo,branch,path,token):
    url = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}"
    headers = {"Authorization": f"token {token}"} if token else {}
    response = requests.get(url,headers=headers)
    response.raise_for_status()

    return response.text


#---------AI Helpers---------
def llm_chat(messages,model,api_key,max_tokens=500):
    url = "https://api.openai.com/v1/chat/completions"

    headers = {"Authorization": f"Bearer {api_key}",
               "Content-Type": "application/json"}
    
    payload = {"model":model, "messages":messages, "max_tokens":max_tokens}

    response = requests.post(url, headers=headers, json=payload, timeout=60)

    data = response.json()
        # Debugging: print errors if they occur
    if "error" in data:
        raise Exception(f"OpenAI API error: {data['error'].get('message')}")
    return data["choices"][0]["message"]["content"].strip()

def summarize_file(path,content,model,api_key):
    prompt = f"Summarize the file {path} in 2-3 sentences:\n\n{content[:1500]}"
    msgs = [{"role":"system","content":"You summarize code files concisely."},
            {"role":"user","content":prompt}]
    return llm_chat(msgs,model,api_key)


def generate_readme(owner, repo, branch, file_summaries, languages, extras, model, api_key):
    langs = ", ".join([f"{EXT_TO_LANG.get(ext, ext)} ({n})" for ext,n in languages.items()])
    prompt = f"""
Repo: {owner}/{repo} (branch: {branch})
Languages: {langs}

Detected files:
- Requirements: {extras.get('requirements')}
- Package.json: {extras.get('package')}
- License: {extras.get('license')}

File summaries:
{"\n".join([f"{p}: {s}" for p,s in file_summaries.items()])}

Write a professional README.md with:
- Title
- Short description
- Features
- Installation & Usage (use requirements.txt or package.json if available)
- Key files
- Contributing
- License note
"""
    msgs = [{"role":"system","content":"You generate Markdown README files."},
            {"role":"user","content":prompt}]
    return llm_chat(msgs, model, api_key, 600)



# --Main--
def main():

    ap = argparse.ArgumentParser()
    ap.add_argument("--owner",required=True);
    ap.add_argument("--repo",required=True);
    ap.add_argument("--branch",default="main");
    ap.add_argument("--out",default="README.md");
    args = ap.parse_args();

    token = os.getenv("GITHUB_TOKEN")
    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("LLM_MODEL","gpt-4o-mini")

    print(f"Generating README for {args.owner}/{args.repo}@{args.branch}")

    tree = get_repo_tree(args.owner,args.repo,args.branch,token)

    #Detect common project files
    extras = {"requirements": None, "package": None, "license": None}
    for f in tree:
        name=f["path"].lower()
        if "requirements.txt" in name: extras["requirements"] = f["path"]
        if "package.json" in name: extras["package"] = f["path"]
        if "license" in name: extras["license"] = f["path"]

    # pick a few text files for summarization
    text_files = [f for f in tree if os.path.splitext(f["path"])[1].lower() in TEXT_EXTS]
    sample = text_files[:5] # pick first 5 text files

    file_summaries, languages = {}, {}

    for f in sample:
        path = f["path"]
        ext = os.path.splitext(path)[1].lower()
        languages[ext] = languages.get(ext,0)+1 #Count how many files per extension

        try:
            content = download_files(args.owner,args.repo,args.branch,path,token)

            if api_key:
                file_summaries[path] = summarize_file(path,content,model,api_key)
            else:
                print("No OPENAI_API_KEY provided, skipping file summarization")
            
            print(f" -{path} summarized")
            time.sleep(1) # to avoid rate limiting
        
        except Exception as e:
            print(f"Failed to download/summarize {path}: {e}")

    if api_key:
        readme = generate_readme(args.owner,args.repo,args.branch,file_summaries,languages,extras,model,api_key)
        print("README generated")
    else:
        print("No OPENAI_API_KEY provided, cannot generate README")
        return
    
    with open(args.out,"w",encoding="utf-8") as f:
        f.write(readme)

    print(f"README saved to {args.out}")
if __name__ == "__main__":
    main()