import {BufferGeometry, Float32BufferAttribute, Matrix3, Mesh, Vector3} from "three";

// Merge same-material pieces in one layer without losing their metre-based UVs.
export function mergeBatch(group,parts) {
  if(parts.length<2) return;
  const source=parts[0], origin=source.position.clone();
  const positions=[], normals=[], uvs=[], indices=[];
  const vector=new Vector3(), rotation=new Matrix3();
  for(const part of parts){
    part.updateMatrix();
    rotation.getNormalMatrix(part.matrix);
    const geometry=part.geometry;
    const {position,normal,uv}=geometry.attributes;
    const offset=positions.length/3;
    for(let i=0;i<position.count;i++){
      vector.fromBufferAttribute(position,i).applyMatrix4(part.matrix).sub(origin);
      positions.push(vector.x,vector.y,vector.z);
      vector.fromBufferAttribute(normal,i).applyNormalMatrix(rotation);
      normals.push(vector.x,vector.y,vector.z);
      uvs.push(uv.getX(i),uv.getY(i));
    }
    const index=geometry.index;
    for(let i=0;i<(index?.count ?? position.count);i++) indices.push(offset+(index ? index.getX(i) : i));
    part.removeFromParent();
  }
  const geometry=new BufferGeometry();
  geometry.setAttribute("position",new Float32BufferAttribute(positions,3));
  geometry.setAttribute("normal",new Float32BufferAttribute(normals,3));
  geometry.setAttribute("uv",new Float32BufferAttribute(uvs,2));
  geometry.setIndex(indices);
  const mesh=new Mesh(geometry,source.material);
  mesh.position.copy(origin);
  mesh.castShadow=source.castShadow;
  mesh.receiveShadow=source.receiveShadow;
  mesh.userData=source.userData;
  group.add(mesh);
}

export function mergeMaterials(group,pieces) {
  const batches=new Map();
  for(const mesh of pieces){
    const key=mesh.material.uuid+"/"+mesh.castShadow+"/"+mesh.receiveShadow;
    if(!batches.has(key)) batches.set(key,[]);
    batches.get(key).push(mesh);
  }
  for(const parts of batches.values()) mergeBatch(group,parts);
}
