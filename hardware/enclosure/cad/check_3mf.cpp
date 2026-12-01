// Independent core 3MF import using the installed Assimp library.
// It verifies mesh/transform interoperability, not Bambu slicer settings.
#include <assimp/Importer.hpp>
#include <assimp/scene.h>
#include <assimp/postprocess.h>
#include <iostream>
#include <iomanip>
#include <algorithm>

double lo[3]={1e20,1e20,1e20},hi[3]={-1e20,-1e20,-1e20};
unsigned long faces=0,instances=0;
void visit(const aiScene* scene,const aiNode* node,const aiMatrix4x4& parent){
    aiMatrix4x4 transform=parent*node->mTransformation;
    for(unsigned i=0;i<node->mNumMeshes;i++){
        const aiMesh* mesh=scene->mMeshes[node->mMeshes[i]];
        faces+=mesh->mNumFaces;instances++;
        for(unsigned v=0;v<mesh->mNumVertices;v++){
            aiVector3D p=transform*mesh->mVertices[v];double q[3]={p.x,p.y,p.z};
            for(int k=0;k<3;k++){lo[k]=std::min(lo[k],q[k]);hi[k]=std::max(hi[k],q[k]);}
        }
    }
    for(unsigned i=0;i<node->mNumChildren;i++)visit(scene,node->mChildren[i],transform);
}
int main(int argc,char**argv){
    if(argc!=2)return 2;
    Assimp::Importer reader;
    const aiScene* scene=reader.ReadFile(argv[1],aiProcess_Triangulate);
    if(!scene){std::cerr<<reader.GetErrorString()<<"\n";return 1;}
    visit(scene,scene->mRootNode,aiMatrix4x4());
    std::cout<<std::setprecision(12)<<"{\"instances\":"<<instances<<",\"faces\":"<<faces<<",\"bounds\":[[";
    for(int k=0;k<3;k++)std::cout<<(k?",":"")<<lo[k];
    std::cout<<"],[";for(int k=0;k<3;k++)std::cout<<(k?",":"")<<hi[k];std::cout<<"]]}\n";
}
